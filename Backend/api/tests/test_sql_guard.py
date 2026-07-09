"""Unit tests for app/sql_guard.py (Phase 8,
document/Phases/phase-8-integration-studio-and-forms.md §4c)."""

from __future__ import annotations

import pytest

from app.sql_guard import SqlGuardError, extract_bind_names, validate_bind_params, validate_saved_query


def test_extract_bind_names_ignores_postgres_double_colon_cast():
    names = extract_bind_names("SELECT price::numeric FROM rooms WHERE date = :date")
    assert names == ["date"]


def test_extract_bind_names_deduplicates_and_preserves_order():
    names = extract_bind_names("SELECT * FROM rooms WHERE date = :date AND capacity >= :party_size AND date < :date")
    assert names == ["date", "party_size"]


def test_validate_saved_query_allows_simple_select():
    sql = validate_saved_query("SELECT * FROM rooms WHERE date = :date", is_write=False, allow_writes=False)
    assert sql == "SELECT * FROM rooms WHERE date = :date"


def test_validate_saved_query_strips_single_trailing_semicolon():
    sql = validate_saved_query("SELECT 1;", is_write=False, allow_writes=False)
    assert sql == "SELECT 1"


def test_validate_saved_query_allows_with_cte():
    validate_saved_query("WITH r AS (SELECT * FROM rooms) SELECT * FROM r", is_write=False, allow_writes=False)


def test_validate_saved_query_rejects_multiple_statements():
    with pytest.raises(SqlGuardError, match="single SQL statement"):
        validate_saved_query("SELECT 1; DROP TABLE rooms;", is_write=False, allow_writes=False)


def test_validate_saved_query_rejects_sql_comments():
    with pytest.raises(SqlGuardError, match="comments"):
        validate_saved_query("SELECT 1 -- sneaky", is_write=False, allow_writes=False)


def test_validate_saved_query_rejects_write_keyword_in_read_mode():
    with pytest.raises(SqlGuardError, match="not allowed in a read-only query"):
        validate_saved_query("SELECT * FROM rooms WHERE 1=1 OR (DELETE FROM rooms) IS NULL", is_write=False, allow_writes=False)


def test_validate_saved_query_rejects_non_select_first_word_in_read_mode():
    with pytest.raises(SqlGuardError, match="must start with SELECT"):
        validate_saved_query("UPDATE rooms SET price = 0", is_write=False, allow_writes=False)


@pytest.mark.parametrize("keyword", ["DROP", "ALTER", "TRUNCATE", "GRANT", "REVOKE", "CREATE", "EXEC", "CALL", "MERGE"])
def test_validate_saved_query_always_rejects_forbidden_keywords(keyword):
    with pytest.raises(SqlGuardError, match=keyword):
        validate_saved_query(f"SELECT {keyword} FROM rooms", is_write=False, allow_writes=False)


def test_validate_saved_query_write_mode_requires_allow_writes():
    with pytest.raises(SqlGuardError, match="allow_writes"):
        validate_saved_query("INSERT INTO bookings (name) VALUES (:name)", is_write=True, allow_writes=False)


def test_validate_saved_query_write_mode_allows_insert_when_enabled():
    sql = validate_saved_query("INSERT INTO bookings (name) VALUES (:name)", is_write=True, allow_writes=True)
    assert sql.startswith("INSERT")


def test_validate_saved_query_write_mode_still_rejects_drop():
    with pytest.raises(SqlGuardError, match="DROP"):
        validate_saved_query("DROP TABLE bookings", is_write=True, allow_writes=True)


def test_validate_saved_query_rejects_empty_sql():
    with pytest.raises(SqlGuardError, match="empty"):
        validate_saved_query("   ", is_write=False, allow_writes=False)


def test_validate_bind_params_passes_when_all_declared():
    validate_bind_params("SELECT * FROM rooms WHERE date = :date", ["date"])


def test_validate_bind_params_rejects_undeclared_param():
    with pytest.raises(SqlGuardError, match="party_size"):
        validate_bind_params("SELECT * FROM rooms WHERE date = :date AND capacity >= :party_size", ["date"])
