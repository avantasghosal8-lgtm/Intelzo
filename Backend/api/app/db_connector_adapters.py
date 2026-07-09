"""Database connector adapter (Phase 8, document/Phases/phase-8-integration-studio-and-forms.md
§4): a real-time, parameterized, mostly-read-only query against a tenant's
own Postgres/MySQL database — the answer for the many SMB systems (a PMS/
POS) that are a database with no API in front of them. Postgres and MySQL
ship this pass (see the phase doc's build order — "postgres, mysql first");
SQL Server/Oracle are deliberately deferred, not implemented —
`_PROVIDER_HANDLERS` is the seam a later pass adds them through without
touching any caller.

A fresh, short-lived connection per call (connect -> query -> close), not a
persistent pool — a v1 simplification, not a correctness gap: occasional
mid-call/mid-automation lookups don't need connection reuse enough to
justify a process-lifetime pool-management story this pass (the same
"no background worker" simplification this project already applies
elsewhere — see e.g. Knowledge Base's inline-processing status note).

Known Postgres limitation, hit live while writing this module's own tests:
asyncpg's extended query protocol needs enough context to infer a bind
parameter's type, so a query that only ever uses `:param` in a context
Postgres can't type-infer from (e.g. `WHERE :param IS NOT NULL` with no
comparison against a real column) fails with "could not determine data
type of parameter $1" — a real query author needs to compare against an
actual typed column, or add an explicit `::type` cast, same as any other
asyncpg-based tool. Not a bug in this adapter; the portal's test console
(§3d/§4b) is exactly where a query author would discover and fix this
before ever wiring the query into a live Lookup node.
"""

from __future__ import annotations

import base64
import datetime as _dt
import re
from decimal import Decimal
from typing import Any, Awaitable, Callable

from .connector_types import RunResult
from .egress_guard import EgressBlockedError, assert_host_allowed
from .sql_guard import SqlGuardError, extract_bind_names, validate_saved_query

_DEFAULT_MAX_ROWS = 50
_MAX_ROWS_CAP = 500
_DEFAULT_CONNECT_TIMEOUT = 5.0
_DEFAULT_STATEMENT_TIMEOUT = 5.0

_ISO_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_ISO_DATETIME_RE = re.compile(r"^\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}(:\d{2})?$")


def _coerce_param_value(value: Any) -> Any:
    """A Lookup/Action node's bind values always arrive as plain JSON
    scalars (str/int/float/bool/None) — a flow's `date`/`datetime`
    FlowVariable is a *string* by the time it reaches here. asyncpg's
    binary protocol requires an exact Python `date`/`datetime` object for a
    DATE/TIMESTAMP column (unlike psycopg2's more lenient text protocol),
    so an ISO-shaped string is opportunistically parsed before binding.
    Anything that doesn't look like a date/datetime passes through
    unchanged — this is a convenience for the common case, not a general
    type system."""
    if isinstance(value, str):
        if _ISO_DATETIME_RE.match(value):
            try:
                return _dt.datetime.fromisoformat(value.replace(" ", "T"))
            except ValueError:
                return value
        if _ISO_DATE_RE.match(value):
            try:
                return _dt.date.fromisoformat(value)
            except ValueError:
                return value
    return value


def _json_safe(value: Any) -> Any:
    if isinstance(value, Decimal):
        return float(value)
    if isinstance(value, (_dt.datetime, _dt.date, _dt.time)):
        return value.isoformat()
    if isinstance(value, (bytes, bytearray)):
        return base64.b64encode(bytes(value)).decode("ascii")
    if isinstance(value, dict):
        return {k: _json_safe(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_json_safe(v) for v in value]
    return value


def _find_query(config: dict[str, Any], operation: str | None) -> dict[str, Any] | None:
    queries = config.get("queries", [])
    name = operation or "default"
    return next((q for q in queries if q.get("name") == name), None)


class DatabaseAdapter:
    async def send(
        self,
        config: dict[str, Any],
        credentials: dict[str, Any],
        payload: dict[str, Any],
        *,
        operation: str | None = None,
    ) -> RunResult:
        query_cfg = _find_query(config, operation)
        if query_cfg is None:
            return RunResult(
                ok=False, response_summary={}, error=f"query '{operation or 'default'}' not found on this connector"
            )

        provider = config.get("provider", "postgres")
        handler = _PROVIDER_HANDLERS.get(provider)
        if handler is None:
            return RunResult(ok=False, response_summary={}, error=f"database provider '{provider}' isn't supported")

        try:
            sql = validate_saved_query(
                query_cfg.get("sql", ""),
                is_write=bool(query_cfg.get("is_write", False)),
                allow_writes=bool(config.get("allow_writes", False)),
            )
        except SqlGuardError as exc:
            return RunResult(ok=False, response_summary={}, error=str(exc))

        try:
            await assert_host_allowed(config.get("host", ""))
        except EgressBlockedError as exc:
            return RunResult(ok=False, response_summary={}, error=str(exc))

        declared_params = query_cfg.get("params", [])
        params = {k: _coerce_param_value(v) for k, v in payload.items() if k in declared_params}
        max_rows = min(int(config.get("max_rows", _DEFAULT_MAX_ROWS)), _MAX_ROWS_CAP)
        statement_timeout = float(config.get("statement_timeout_seconds", _DEFAULT_STATEMENT_TIMEOUT))
        read_only = bool(config.get("read_only", True)) and not query_cfg.get("is_write", False)

        try:
            rows = await handler(
                config, credentials, sql, params, max_rows=max_rows, statement_timeout=statement_timeout,
                read_only=read_only,
            )
        except Exception as exc:  # noqa: BLE001 - any DB driver failure surfaces as a clean adapter error, never a 500
            return RunResult(ok=False, response_summary={}, error=str(exc))

        safe_rows = [_json_safe(r) for r in rows]
        summary: dict[str, Any] = {"_row_count": len(safe_rows), "_rows": safe_rows}
        if safe_rows:
            summary.update(safe_rows[0])
        return RunResult(ok=True, response_summary=summary, error=None)


async def _run_postgres(
    config: dict[str, Any], credentials: dict[str, Any], sql: str, params: dict[str, Any], *,
    max_rows: int, statement_timeout: float, read_only: bool,
) -> list[dict[str, Any]]:
    import asyncpg

    names = extract_bind_names(sql)
    positional_sql = sql
    args: list[Any] = []
    for i, name in enumerate(names, start=1):
        positional_sql = positional_sql.replace(f":{name}", f"${i}")
        args.append(params.get(name))

    conn = await asyncpg.connect(
        host=config["host"], port=int(config.get("port", 5432)), database=config["database"],
        user=config.get("username", ""), password=credentials.get("password", ""),
        timeout=float(config.get("connect_timeout_seconds", _DEFAULT_CONNECT_TIMEOUT)),
    )
    try:
        await conn.execute(f"SET statement_timeout = {int(statement_timeout * 1000)}")
        if read_only:
            async with conn.transaction(readonly=True):
                rows = await conn.fetch(positional_sql, *args)
        else:
            rows = await conn.fetch(positional_sql, *args)
        return [dict(r) for r in rows][:max_rows]
    finally:
        await conn.close()


async def _run_mysql(
    config: dict[str, Any], credentials: dict[str, Any], sql: str, params: dict[str, Any], *,
    max_rows: int, statement_timeout: float, read_only: bool,
) -> list[dict[str, Any]]:
    import aiomysql

    names = extract_bind_names(sql)
    pyformat_sql = sql
    for name in names:
        pyformat_sql = pyformat_sql.replace(f":{name}", f"%({name})s")

    conn = await aiomysql.connect(
        host=config["host"], port=int(config.get("port", 3306)), db=config["database"],
        user=config.get("username", ""), password=credentials.get("password", ""),
        connect_timeout=float(config.get("connect_timeout_seconds", _DEFAULT_CONNECT_TIMEOUT)),
        cursorclass=aiomysql.DictCursor,
    )
    try:
        async with conn.cursor() as cur:
            # MySQL's non-strict SQL mode (still the default in many
            # installs) silently truncates/coerces an invalid value on a
            # write (INSERT/UPDATE) instead of raising — this makes that a
            # real error on the write path instead. Verified live against a
            # real MySQL 8 container that this does *not* change read-side
            # WHERE-clause comparison leniency (MySQL parses a malformed
            # date literal's leading valid-looking prefix even in strict
            # mode) — that leniency is contained, not a SQL injection risk,
            # since PyMySQL's own parameter escaping (verified via
            # `cursor.mogrify`) never lets a bind value break out of its
            # quoted string literal.
            await cur.execute("SET SESSION sql_mode = 'STRICT_ALL_TABLES'")
            await cur.execute(f"SET SESSION MAX_EXECUTION_TIME={int(statement_timeout * 1000)}")
            if read_only:
                await cur.execute("SET SESSION TRANSACTION READ ONLY")
            await cur.execute(pyformat_sql, params)
            rows = await cur.fetchmany(max_rows)
            return list(rows)
    finally:
        conn.close()


_PROVIDER_HANDLERS: dict[str, Callable[..., Awaitable[list[dict[str, Any]]]]] = {
    "postgres": _run_postgres,
    "mysql": _run_mysql,
}


async def introspect_schema(config: dict[str, Any], credentials: dict[str, Any]) -> list[dict[str, Any]]:
    """Backs the portal's schema-browser tree (§4b) — tables -> columns/
    types, read from `information_schema` so it works identically across
    both supported providers' own SQL dialects."""
    await assert_host_allowed(config.get("host", ""))
    provider = config.get("provider", "postgres")
    if provider == "postgres":
        return await _introspect_postgres(config, credentials)
    if provider == "mysql":
        return await _introspect_mysql(config, credentials)
    raise ValueError(f"schema browsing isn't supported for provider '{provider}'")


async def _introspect_postgres(config: dict[str, Any], credentials: dict[str, Any]) -> list[dict[str, Any]]:
    import asyncpg

    conn = await asyncpg.connect(
        host=config["host"], port=int(config.get("port", 5432)), database=config["database"],
        user=config.get("username", ""), password=credentials.get("password", ""),
        timeout=float(config.get("connect_timeout_seconds", _DEFAULT_CONNECT_TIMEOUT)),
    )
    try:
        rows = await conn.fetch(
            "SELECT table_schema, table_name, column_name, data_type FROM information_schema.columns "
            "WHERE table_schema NOT IN ('pg_catalog', 'information_schema') "
            "ORDER BY table_schema, table_name, ordinal_position"
        )
    finally:
        await conn.close()

    tables: dict[tuple[str, str], list[dict[str, str]]] = {}
    for r in rows:
        key = (r["table_schema"], r["table_name"])
        tables.setdefault(key, []).append({"name": r["column_name"], "data_type": r["data_type"]})
    return [{"schema_name": k[0], "name": k[1], "columns": v} for k, v in tables.items()]


async def _introspect_mysql(config: dict[str, Any], credentials: dict[str, Any]) -> list[dict[str, Any]]:
    import aiomysql

    conn = await aiomysql.connect(
        host=config["host"], port=int(config.get("port", 3306)), db=config["database"],
        user=config.get("username", ""), password=credentials.get("password", ""),
        connect_timeout=float(config.get("connect_timeout_seconds", _DEFAULT_CONNECT_TIMEOUT)),
        cursorclass=aiomysql.DictCursor,
    )
    try:
        async with conn.cursor() as cur:
            # Explicit lowercase aliases: MySQL's information_schema.columns
            # is itself defined with uppercase column names (TABLE_NAME,
            # COLUMN_NAME, DATA_TYPE) and returns them uppercase regardless
            # of how they're referenced in the SELECT list — verified live
            # against a real MySQL 8 container. Aliasing avoids depending on
            # that quirk (and matches Postgres's naturally-lowercase result
            # from `_introspect_postgres` above, so both handlers hand the
            # router the same shape).
            await cur.execute(
                "SELECT table_name AS tbl_name, column_name AS col_name, data_type AS col_type "
                "FROM information_schema.columns WHERE table_schema = %s ORDER BY table_name, ordinal_position",
                (config["database"],),
            )
            rows = await cur.fetchall()
    finally:
        conn.close()

    tables: dict[str, list[dict[str, str]]] = {}
    for r in rows:
        tables.setdefault(r["tbl_name"], []).append({"name": r["col_name"], "data_type": r["col_type"]})
    return [{"schema_name": config["database"], "name": k, "columns": v} for k, v in tables.items()]
