"""Tests for app/db_connector_adapters.py (Phase 8,
document/Phases/phase-8-integration-studio-and-forms.md §4) — run against
the real dev Postgres (this project's standing "don't mock the database"
pattern, not a fake connection), proving bind-parameter safety and the
SQL-guard's enforcement for real, not just against a mocked driver.
"""

from __future__ import annotations

import pytest
from sqlalchemy import text

from app.db import owner_session
from app.db_connector_adapters import DatabaseAdapter, introspect_schema
from app.settings import settings

pytestmark = pytest.mark.asyncio

_DB_CONFIG = {
    "provider": "postgres",
    "host": "localhost",
    "port": 5433,
    "database": "intelzo",
    "username": "intelzo_owner",
    "read_only": True,
    "queries": [
        {
            "name": "check_availability",
            "sql": "SELECT room_type, price FROM phase8_test_rooms WHERE date = :date ORDER BY price",
            "params": ["date"],
            "is_write": False,
        }
    ],
}
_DB_CREDENTIALS = {"password": "intelzo_dev_only"}


@pytest.fixture(autouse=True)
def _allow_private_network(monkeypatch):
    # localhost is loopback — blocked by default by the SSRF guard; this
    # deployment's own test/dev Postgres running on the same host is
    # exactly the legitimate single-box case the override exists for.
    monkeypatch.setattr(settings, "egress_guard_allow_private_network", True)


@pytest.fixture(autouse=True)
async def _phase8_test_table():
    async with owner_session() as db:
        await db.execute(text("DROP TABLE IF EXISTS phase8_test_rooms"))
        await db.execute(
            text(
                "CREATE TABLE phase8_test_rooms (id serial PRIMARY KEY, room_type text, date date, price numeric)"
            )
        )
        await db.execute(
            text(
                "INSERT INTO phase8_test_rooms (room_type, date, price) VALUES "
                "('deluxe', '2026-08-20', 4200), ('standard', '2026-08-20', 2800)"
            )
        )
    yield
    async with owner_session() as db:
        await db.execute(text("DROP TABLE IF EXISTS phase8_test_rooms"))


async def test_database_adapter_runs_real_parameterized_query():
    adapter = DatabaseAdapter()
    result = await adapter.send(_DB_CONFIG, _DB_CREDENTIALS, {"date": "2026-08-20"}, operation="check_availability")
    assert result.ok
    assert result.response_summary["_row_count"] == 2
    assert result.response_summary["room_type"] == "standard"  # first row (lowest price, ORDER BY price)
    assert result.response_summary["price"] == 2800.0


async def test_database_adapter_bind_param_is_not_sql_injectable():
    adapter = DatabaseAdapter()
    malicious = "2026-08-20' OR '1'='1"
    result = await adapter.send(_DB_CONFIG, _DB_CREDENTIALS, {"date": malicious}, operation="check_availability")
    # A real parameterized query treats this as a literal (invalid) date
    # value, not a SQL fragment — it must fail to parse as a date, not
    # return every row in the table.
    assert not result.ok


async def test_database_adapter_no_rows_returns_empty_not_error():
    adapter = DatabaseAdapter()
    result = await adapter.send(_DB_CONFIG, _DB_CREDENTIALS, {"date": "2099-01-01"}, operation="check_availability")
    assert result.ok
    assert result.response_summary["_row_count"] == 0
    assert "room_type" not in result.response_summary


async def test_database_adapter_unknown_operation_reports_clean_error():
    adapter = DatabaseAdapter()
    result = await adapter.send(_DB_CONFIG, _DB_CREDENTIALS, {}, operation="does_not_exist")
    assert not result.ok
    assert "not found" in result.error


async def test_database_adapter_rejects_write_query_when_allow_writes_disabled():
    config = dict(_DB_CONFIG, queries=[
        {"name": "insert_room", "sql": "INSERT INTO phase8_test_rooms (room_type, date, price) VALUES (:rt, :d, :p)",
         "params": ["rt", "d", "p"], "is_write": True}
    ])
    adapter = DatabaseAdapter()
    result = await adapter.send(
        config, _DB_CREDENTIALS, {"rt": "suite", "d": "2026-09-01", "p": 9000}, operation="insert_room"
    )
    assert not result.ok
    assert "allow_writes" in result.error


async def test_database_adapter_allows_write_query_when_explicitly_enabled():
    config = dict(
        _DB_CONFIG,
        allow_writes=True,
        queries=[
            {
                "name": "insert_room",
                "sql": "INSERT INTO phase8_test_rooms (room_type, date, price) VALUES (:rt, :d, :p)",
                "params": ["rt", "d", "p"],
                "is_write": True,
            }
        ],
    )
    adapter = DatabaseAdapter()
    result = await adapter.send(
        config, _DB_CREDENTIALS, {"rt": "suite", "d": "2026-09-01", "p": 9000}, operation="insert_room"
    )
    assert result.ok

    async with owner_session() as db:
        rows = (await db.execute(text("SELECT room_type FROM phase8_test_rooms WHERE room_type = 'suite'"))).all()
    assert len(rows) == 1


async def test_database_adapter_rejects_query_with_forbidden_keyword_even_with_allow_writes():
    config = dict(_DB_CONFIG, allow_writes=True, queries=[
        {"name": "bad", "sql": "DROP TABLE phase8_test_rooms", "params": [], "is_write": True}
    ])
    adapter = DatabaseAdapter()
    result = await adapter.send(config, _DB_CREDENTIALS, {}, operation="bad")
    assert not result.ok
    assert "DROP" in result.error


async def test_database_adapter_max_rows_caps_result_size():
    config = dict(_DB_CONFIG, max_rows=1)
    adapter = DatabaseAdapter()
    result = await adapter.send(config, _DB_CREDENTIALS, {"date": "2026-08-20"}, operation="check_availability")
    assert result.ok
    assert result.response_summary["_row_count"] == 1


async def test_introspect_schema_finds_real_table_and_columns():
    tables = await introspect_schema(_DB_CONFIG, _DB_CREDENTIALS)
    match = next((t for t in tables if t["name"] == "phase8_test_rooms"), None)
    assert match is not None
    column_names = {c["name"] for c in match["columns"]}
    assert {"room_type", "date", "price"}.issubset(column_names)


async def test_database_adapter_blocks_ssrf_when_override_disabled(monkeypatch):
    monkeypatch.setattr(settings, "egress_guard_allow_private_network", False)
    adapter = DatabaseAdapter()
    result = await adapter.send(_DB_CONFIG, _DB_CREDENTIALS, {"date": "2026-08-20"}, operation="check_availability")
    assert not result.ok
    assert "loopback/private-network" in result.error


# -- MySQL — a real, separately-started `mysql:8.0` container (this
# session's own verification step, not committed CI infra) proving the
# second supported provider isn't just "the same code path, untested". --

_MYSQL_CONFIG = {
    "provider": "mysql",
    "host": "localhost",
    "port": 33061,
    "database": "intelzo_test",
    "username": "root",
    "read_only": True,
    "queries": [
        {
            "name": "check_availability",
            "sql": "SELECT room_type, price FROM phase8_test_rooms WHERE date = :date ORDER BY price",
            "params": ["date"],
            "is_write": False,
        }
    ],
}
_MYSQL_CREDENTIALS = {"password": "testroot"}


async def _mysql_available() -> bool:
    import aiomysql

    try:
        conn = await aiomysql.connect(
            host="localhost", port=33061, user="root", password="testroot", connect_timeout=2.0
        )
    except Exception:  # noqa: BLE001 - aiomysql wraps a plain connection refusal in its own
        # OperationalError (not OSError, verified live once the throwaway MySQL
        # container was removed) — this is purely an availability probe, so any
        # failure to connect means "not available", not a specific error type.
        return False
    conn.close()
    return True


@pytest.fixture
async def _phase8_mysql_test_table():
    if not await _mysql_available():
        pytest.skip("no local MySQL test container on :33061 — see this session's verification notes")
    import aiomysql

    conn = await aiomysql.connect(host="localhost", port=33061, user="root", password="testroot", db="intelzo_test")
    try:
        async with conn.cursor() as cur:
            await cur.execute("DROP TABLE IF EXISTS phase8_test_rooms")
            await cur.execute(
                "CREATE TABLE phase8_test_rooms (id INT AUTO_INCREMENT PRIMARY KEY, room_type VARCHAR(50), "
                "date DATE, price DECIMAL(10,2))"
            )
            await cur.execute(
                "INSERT INTO phase8_test_rooms (room_type, date, price) VALUES "
                "('deluxe', '2026-08-20', 4200), ('standard', '2026-08-20', 2800)"
            )
        await conn.commit()
    finally:
        conn.close()
    yield
    conn = await aiomysql.connect(host="localhost", port=33061, user="root", password="testroot", db="intelzo_test")
    try:
        async with conn.cursor() as cur:
            await cur.execute("DROP TABLE IF EXISTS phase8_test_rooms")
        await conn.commit()
    finally:
        conn.close()


async def test_mysql_adapter_runs_real_parameterized_query(_phase8_mysql_test_table):
    adapter = DatabaseAdapter()
    result = await adapter.send(
        _MYSQL_CONFIG, _MYSQL_CREDENTIALS, {"date": "2026-08-20"}, operation="check_availability"
    )
    assert result.ok
    assert result.response_summary["_row_count"] == 2
    assert result.response_summary["room_type"] == "standard"
    assert float(result.response_summary["price"]) == 2800.0


async def test_mysql_adapter_bind_param_is_not_sql_injectable(_phase8_mysql_test_table):
    """MySQL's own date-comparison coercion is lenient (unlike Postgres,
    which cleanly rejects the whole malformed literal) — verified live that
    PyMySQL's parameter escaping backslash-escapes the embedded quotes
    (`cursor.mogrify` produces one safely-quoted string literal, not a
    broken-out clause), so this asserts the actual injection-relevant
    property: an `OR '1'='1'`-style payload never bypasses the WHERE
    filter to return rows for a date that was never actually requested."""
    adapter = DatabaseAdapter()
    malicious = "2099-01-01' OR '1'='1"  # no test row has this date — a real injection would return both
    result = await adapter.send(
        _MYSQL_CONFIG, _MYSQL_CREDENTIALS, {"date": malicious}, operation="check_availability"
    )
    assert result.response_summary.get("_row_count", 0) == 0


async def test_mysql_introspect_schema_finds_real_table_and_columns(_phase8_mysql_test_table):
    tables = await introspect_schema(_MYSQL_CONFIG, _MYSQL_CREDENTIALS)
    match = next((t for t in tables if t["name"] == "phase8_test_rooms"), None)
    assert match is not None
    column_names = {c["name"] for c in match["columns"]}
    assert {"room_type", "date", "price"}.issubset(column_names)
