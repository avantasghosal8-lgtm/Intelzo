"""Shared Postgres full-text-search helper (Phase 3.3 + 3.5). `plainto_tsquery`
ANDs every term, which zeroes out results the instant any single word in a
natural-language query is absent from the source text — see
document/Phases/phase-3.3-knowledge-base.md's status note for the concrete
bug this caused. Rewriting '&' -> '|' turns it into an OR query instead:
any term matching is enough to surface a row, and `ts_rank` still ranks
better-matching rows higher.
"""

from __future__ import annotations

from sqlalchemy import Text, cast, func
from sqlalchemy.sql.elements import ColumnElement


def or_tsquery(query_text: str) -> ColumnElement:
    and_tsquery = func.plainto_tsquery("english", query_text)
    return func.to_tsquery("english", func.replace(cast(and_tsquery, Text), "&", "|"))
