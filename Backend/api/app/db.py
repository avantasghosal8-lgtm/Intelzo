"""Async DB session management with per-request tenant context.

Every tenant-scoped query must go through `tenant_session(tenant_id)`, which
runs `SET LOCAL app.tenant_id` inside the session's transaction before
handing the session back — this is what makes the RLS policies (migration
0001) actually take effect. There is deliberately no "give me a session with
no tenant context" helper for tenant-owned tables: repositories/routes that
need one always have to say which tenant, structurally ruling out the
"forgot the WHERE tenant_id=" class of bug (see phase-2 doc §3, "Defense in
depth").

`service_session()` is the agent/internal equivalent — same RLS policies
(the `service_user` DB role is not a bypass), just authenticated via
X-Service-Token instead of a user JWT (see auth.py).

Testing note: these engines are module-level singletons, created once at
import time. pytest-asyncio scopes fixtures and test *functions*
independently — both must be configured to share one event loop for the
whole test session (see tests/pyproject.toml's
asyncio_default_{fixture,test}_loop_scope = "session"), or a pooled
connection opened under one test's loop gets reused under a different
test's loop and raises "attached to a different loop". Got this wrong once
(worked around it with NullPool, i.e. no pooling at all, instead of finding
the actual mismatch) — that dropped the test suite runtime from 26s to
8 minutes for no correctness benefit. Normal pooling is correct once the
loop scope is actually fixed.
"""

from __future__ import annotations

from collections.abc import AsyncGenerator
from contextlib import AbstractAsyncContextManager, asynccontextmanager

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from .settings import settings

# Three engines, one per DB role actually used at runtime (owner is used only
# by scripts/seed.py and tests, never by request-handling routes).
engine_app = create_async_engine(settings.database_url, pool_pre_ping=True)
engine_service = create_async_engine(settings.database_url_service, pool_pre_ping=True)
engine_owner = create_async_engine(settings.database_url_owner, pool_pre_ping=True)

SessionApp = async_sessionmaker(engine_app, expire_on_commit=False)
SessionService = async_sessionmaker(engine_service, expire_on_commit=False)
SessionOwner = async_sessionmaker(engine_owner, expire_on_commit=False)


@asynccontextmanager
async def tenant_session(
    tenant_id: str, *, sessionmaker: async_sessionmaker = SessionApp
) -> AsyncGenerator[AsyncSession, None]:
    async with sessionmaker() as session, session.begin():
        # SET LOCAL doesn't accept bind parameters (Postgres parses the
        # value as a literal, not a query param) — set_config() is the
        # parameterizable equivalent; third arg true = local to the
        # transaction, same lifetime as SET LOCAL would have.
        await session.execute(
            text("SELECT set_config('app.tenant_id', :tid, true)"), {"tid": tenant_id}
        )
        yield session


def service_session(tenant_id: str) -> AbstractAsyncContextManager[AsyncSession]:
    """Same as tenant_session, using the service_user DB role — for internal
    (agent-facing) routes authenticated via X-Service-Token rather than a
    user JWT."""
    return tenant_session(tenant_id, sessionmaker=SessionService)


@asynccontextmanager
async def owner_session() -> AsyncGenerator[AsyncSession, None]:
    """No tenant context — only for scripts/seed.py and RLS tests that need
    to write across tenants or verify isolation from outside it. Never used
    by request-handling routes."""
    async with SessionOwner() as session, session.begin():
        yield session
