"""Guardrails for Phase 8's `database` connector saved queries
(document/Phases/phase-8-integration-studio-and-forms.md §4c): named
bind-parameters only, single statement, SELECT-only unless the connector
and the specific query both opt into writes. Deliberately not a full SQL
parser — a small set of regex/keyword checks that structurally reject the
common injection/misuse shapes, not a guarantee against a determined author
deliberately trying to defeat their own connector. The trust boundary here
is "a tenant's own flow/connector author", the same level everything else
in this connector config already trusts (see the phase doc's §4c)."""

from __future__ import annotations

import re

_BIND_RE = re.compile(r"(?<!:):(?!:)([a-zA-Z_][a-zA-Z0-9_]*)")
_WRITE_KEYWORDS = ("INSERT", "UPDATE", "DELETE")
_ALWAYS_FORBIDDEN_KEYWORDS = (
    "DROP", "ALTER", "TRUNCATE", "GRANT", "REVOKE", "CREATE", "EXEC", "EXECUTE", "CALL", "MERGE",
)
_KEYWORD_RE_CACHE: dict[str, re.Pattern[str]] = {}


class SqlGuardError(ValueError):
    pass


def extract_bind_names(sql: str) -> list[str]:
    """Ordered, de-duplicated `:name` bind parameters — skips Postgres `::type`
    casts via the surrounding negative lookaround (see the module-level regex)."""
    seen: list[str] = []
    for name in _BIND_RE.findall(sql):
        if name not in seen:
            seen.append(name)
    return seen


def _contains_keyword(sql: str, keyword: str) -> bool:
    pattern = _KEYWORD_RE_CACHE.get(keyword)
    if pattern is None:
        pattern = re.compile(rf"\b{keyword}\b", re.IGNORECASE)
        _KEYWORD_RE_CACHE[keyword] = pattern
    return bool(pattern.search(sql))


def validate_saved_query(sql: str, *, is_write: bool, allow_writes: bool) -> str:
    """Returns the SQL with a single optional trailing semicolon stripped.
    Raises `SqlGuardError` on anything this connector/query combination
    shouldn't be allowed to run."""
    stripped = sql.strip()
    if not stripped:
        raise SqlGuardError("query is empty")

    if stripped.endswith(";"):
        stripped = stripped[:-1].rstrip()
    if ";" in stripped:
        raise SqlGuardError("only a single SQL statement is allowed per saved query")
    if "--" in stripped or "/*" in stripped:
        raise SqlGuardError("SQL comments are not allowed in a saved query")

    for keyword in _ALWAYS_FORBIDDEN_KEYWORDS:
        if _contains_keyword(stripped, keyword):
            raise SqlGuardError(f"'{keyword}' is never allowed in a saved query")

    first_word_match = re.match(r"^\s*(\w+)", stripped)
    first_word = first_word_match.group(1).upper() if first_word_match else ""

    if is_write:
        if not allow_writes:
            raise SqlGuardError("this connector doesn't have allow_writes enabled")
        if first_word not in _WRITE_KEYWORDS:
            raise SqlGuardError(f"a query marked is_write must start with INSERT/UPDATE/DELETE, not '{first_word}'")
    else:
        if first_word not in ("SELECT", "WITH"):
            raise SqlGuardError(f"a read-only query must start with SELECT or WITH, not '{first_word}'")
        for keyword in _WRITE_KEYWORDS:
            if _contains_keyword(stripped, keyword):
                raise SqlGuardError(f"'{keyword}' is not allowed in a read-only query")

    return stripped


def validate_bind_params(sql: str, declared_params: list[str]) -> None:
    used = set(extract_bind_names(sql))
    missing = used - set(declared_params)
    if missing:
        raise SqlGuardError(f"query uses bind parameter(s) {sorted(missing)} not listed in this query's params")
