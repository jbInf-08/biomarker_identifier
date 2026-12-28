"""Research projects + webhook delivery log.

Revision ID: 20250417_0002
Revises: 20250325_0001
Create Date: 2025-04-17
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "20250417_0002"
down_revision: Union[str, None] = "20250325_0001"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _table_exists(bind, name: str) -> bool:
    insp = sa.inspect(bind)
    return name in insp.get_table_names()


def upgrade() -> None:
    # Columns referencing users.id are sa.UUID(), not sa.String(36): the model
    # declares User.id as postgresql UUID(as_uuid=True), and every ORM column
    # that points at it in app/models/platform_models.py is UUID too. Declared
    # as String(36) here, PostgreSQL rejected the constraint outright --
    # "foreign key constraint ... cannot be implemented", DatatypeMismatch --
    # which went unseen for as long as this revision never ran against a
    # database that actually had a users table. tenants.id really is String:
    # Tenant.id is Column(String, ...).
    bind = op.get_bind()

    if not _table_exists(bind, "research_projects"):
        op.create_table(
            "research_projects",
            sa.Column("id", sa.String(36), primary_key=True),
            sa.Column("tenant_id", sa.String(), sa.ForeignKey("tenants.id"), nullable=True),
            sa.Column("name", sa.String(255), nullable=False),
            sa.Column("description", sa.Text(), nullable=True),
            sa.Column("owner_user_id", sa.UUID(), sa.ForeignKey("users.id"), nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        )
        op.create_index("ix_research_projects_tenant_id", "research_projects", ["tenant_id"])
        # The ORM marks owner_user_id and created_at index=True as well; this
        # revision created only the tenant_id index. The gap stayed invisible
        # for as long as CI fell back to create_all, which builds every index
        # the models declare. scripts/check_migrated_schema.py now compares
        # indexes, so a repeat of this fails the build.
        op.create_index(
            "ix_research_projects_owner_user_id", "research_projects", ["owner_user_id"]
        )
        op.create_index(
            "ix_research_projects_created_at", "research_projects", ["created_at"]
        )

    if not _table_exists(bind, "project_members"):
        op.create_table(
            "project_members",
            sa.Column("id", sa.String(36), primary_key=True),
            sa.Column(
                "project_id",
                sa.String(36),
                sa.ForeignKey("research_projects.id"),
                nullable=False,
            ),
            sa.Column("user_id", sa.UUID(), sa.ForeignKey("users.id"), nullable=False),
            sa.Column("role", sa.String(32), nullable=False, server_default="viewer"),
            sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        )
        op.create_index("ix_project_members_project_id", "project_members", ["project_id"])
        op.create_index("ix_project_members_user_id", "project_members", ["user_id"])

    if not _table_exists(bind, "webhook_delivery_logs"):
        op.create_table(
            "webhook_delivery_logs",
            sa.Column("id", sa.String(36), primary_key=True),
            sa.Column(
                "webhook_id",
                sa.String(36),
                sa.ForeignKey("webhook_subscriptions.id"),
                nullable=False,
            ),
            sa.Column("user_id", sa.UUID(), sa.ForeignKey("users.id"), nullable=False),
            sa.Column("event", sa.String(80), nullable=False),
            sa.Column("idempotency_key", sa.String(64), nullable=False),
            sa.Column("payload_hash", sa.String(64), nullable=False),
            sa.Column("http_status", sa.Integer(), nullable=True),
            sa.Column("attempts", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("status", sa.String(20), nullable=False, server_default="pending"),
            sa.Column("last_error", sa.Text(), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=True),
        )
        op.create_index(
            "ix_webhook_delivery_logs_webhook_id", "webhook_delivery_logs", ["webhook_id"]
        )
        op.create_index(
            "ix_webhook_delivery_logs_idempotency_key",
            "webhook_delivery_logs",
            ["idempotency_key"],
        )
        op.create_index(
            "ix_webhook_delivery_logs_user_id", "webhook_delivery_logs", ["user_id"]
        )
        op.create_index(
            "ix_webhook_delivery_logs_event", "webhook_delivery_logs", ["event"]
        )
        op.create_index(
            "ix_webhook_delivery_logs_created_at",
            "webhook_delivery_logs",
            ["created_at"],
        )


def downgrade() -> None:
    bind = op.get_bind()

    if _table_exists(bind, "webhook_delivery_logs"):
        op.drop_table("webhook_delivery_logs")

    if _table_exists(bind, "project_members"):
        op.drop_table("project_members")

    if _table_exists(bind, "research_projects"):
        op.drop_table("research_projects")
