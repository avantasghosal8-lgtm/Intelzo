"""add billing (subscriptions, invoices, usage_alerts, plans.is_active) and platform_admins

Revision ID: d4f7b2e91a3c
Revises: a2f1470ac060
Create Date: 2026-07-04 19:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = 'd4f7b2e91a3c'
down_revision: Union[str, Sequence[str], None] = 'a2f1470ac060'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

# Phase 5 (document/Phases/phase-5-usage-billing-and-costs.md §5/§3a):
# subscriptions/invoices/usage_alerts are tenant-owned (RLS like every other
# tenant table); platform_admins is deliberately the opposite of `plans`/
# `did_pool` (global, no tenant_id) — those two are readable by app_user/
# service_user because tenant-facing routes need to read them, but
# platform_admins never is: only app/routers/admin_auth.py touches it, and
# only via owner_session() (the one cross-tenant-capable role), so it gets
# no grant to app_user/service_user at all. That's the actual security
# boundary for "no platform-operator auth concept existed before this" —
# not a new DB role, just a table only the owner role can see.
_TENANT_SCOPED_TABLES = ["subscriptions", "invoices", "usage_alerts"]


def upgrade() -> None:
    op.add_column("plans", sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()))

    op.create_table(
        "platform_admins",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("email", sa.String(), nullable=False),
        sa.Column("password_hash", sa.String(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("email"),
    )

    op.create_table(
        "subscriptions",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("tenant_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("plan_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("period_start", sa.DateTime(timezone=True), nullable=False),
        sa.Column("period_end", sa.DateTime(timezone=True), nullable=False),
        sa.Column("status", sa.String(), nullable=False, server_default="active"),  # active|superseded|canceled
        sa.Column("source", sa.String(), nullable=False),  # manual|razorpay_webhook
        sa.Column("actor", sa.String(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"]),
        sa.ForeignKeyConstraint(["plan_id"], ["plans.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_subscriptions_tenant_id", "subscriptions", ["tenant_id"])

    op.create_table(
        "invoices",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("tenant_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("month", sa.String(), nullable=False),
        sa.Column("plan_amount_inr", sa.Numeric(), nullable=False),
        sa.Column("overage_amount_inr", sa.Numeric(), nullable=False, server_default="0"),
        sa.Column("line_items", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("status", sa.String(), nullable=False, server_default="draft"),  # draft|issued|paid
        sa.Column("issued_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("paid_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("tenant_id", "month", name="uq_invoices_tenant_month"),
    )
    op.create_index("ix_invoices_tenant_id", "invoices", ["tenant_id"])

    op.create_table(
        "usage_alerts",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("tenant_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("month", sa.String(), nullable=False),
        sa.Column("metric", sa.String(), nullable=False),
        sa.Column("threshold_pct", sa.Integer(), nullable=False),
        sa.Column("notified_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("tenant_id", "month", "metric", "threshold_pct", name="uq_usage_alerts_dedupe"),
    )
    op.create_index("ix_usage_alerts_tenant_id", "usage_alerts", ["tenant_id"])

    op.execute(
        f"GRANT SELECT, INSERT, UPDATE, DELETE ON {', '.join(_TENANT_SCOPED_TABLES)} "
        f"TO app_user, service_user"
    )
    for table in _TENANT_SCOPED_TABLES:
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")
        op.execute(
            f"CREATE POLICY tenant_isolation ON {table} "
            f"USING (tenant_id = current_setting('app.tenant_id')::uuid)"
        )


def downgrade() -> None:
    for table in _TENANT_SCOPED_TABLES:
        op.execute(f"DROP POLICY IF EXISTS tenant_isolation ON {table}")
    op.execute(f"REVOKE ALL ON {', '.join(_TENANT_SCOPED_TABLES)} FROM app_user, service_user")
    op.drop_table("usage_alerts")
    op.drop_table("invoices")
    op.drop_table("subscriptions")
    op.drop_table("platform_admins")
    op.drop_column("plans", "is_active")
