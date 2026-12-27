"""Initial schema: every table mapped onto ``app.core.database.Base``.

This revision used to be empty. Its docstring said the schema was "managed by
init_db / autogenerate in future", and ``upgrade()`` was a bare ``pass``, so a
database built only from migrations got no tables at all -- while revisions
0002 and 0004 went on to declare foreign keys against ``tenants.id`` and
``users.id``, and 0003 against ``analysis_runs.id``. ``alembic upgrade head``
could therefore only ever succeed on a database that ``Base.metadata.create_all``
had already populated.

The 37 tables below are what ``Base.metadata`` holds once every module that maps
onto it is imported -- see the note in ``alembic/env.py`` about why importing the
``app.models`` package alone was not enough.

``research_projects``, ``project_members`` and ``webhook_delivery_logs`` are
deliberately absent: revision 0002 creates those three unguarded, so creating
them here as well would make 0002 fail on "relation already exists".

Each table is guarded, in the manner of revisions 0003 and 0004, so that a
database already built by ``create_all`` -- the case the original empty baseline
was trying to accommodate -- can be migrated without being stamped first.

Revision ID: 20250325_0001
Revises:
Create Date: 2025-03-25
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "20250325_0001"
down_revision: Union[str, None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _table_exists(bind, name: str) -> bool:
    insp = sa.inspect(bind)
    return name in insp.get_table_names()


def upgrade() -> None:
    """Apply migration."""
    bind = op.get_bind()

    if not _table_exists(bind, "federated_communication_logs"):
        op.create_table(
            "federated_communication_logs",
            sa.Column("id", sa.Integer(), nullable=False),
            sa.Column("participant_id", sa.String(length=100), nullable=False),
            sa.Column("round_id", sa.String(length=100), nullable=True),
            sa.Column("action", sa.String(length=50), nullable=False),
            sa.Column("data_size", sa.Integer(), nullable=False),
            sa.Column("encryption_used", sa.Boolean(), nullable=True),
            sa.Column("timestamp", sa.DateTime(), nullable=True),
            sa.Column("success", sa.Boolean(), nullable=True),
            sa.Column("error_message", sa.Text(), nullable=True),
            sa.Column("meta_data", sa.JSON(), nullable=True),
            sa.PrimaryKeyConstraint("id"),
        )
        op.create_index(
            op.f("ix_federated_communication_logs_id"),
            "federated_communication_logs",
            ["id"],
            unique=False,
        )
        op.create_index(
            op.f("ix_federated_communication_logs_participant_id"),
            "federated_communication_logs",
            ["participant_id"],
            unique=False,
        )
        op.create_index(
            op.f("ix_federated_communication_logs_round_id"),
            "federated_communication_logs",
            ["round_id"],
            unique=False,
        )
        op.create_index(
            op.f("ix_federated_communication_logs_timestamp"),
            "federated_communication_logs",
            ["timestamp"],
            unique=False,
        )

    if not _table_exists(bind, "federated_evaluations"):
        op.create_table(
            "federated_evaluations",
            sa.Column("id", sa.Integer(), nullable=False),
            sa.Column("model_id", sa.String(length=100), nullable=False),
            sa.Column("round_id", sa.String(length=100), nullable=True),
            sa.Column("evaluation_type", sa.String(length=50), nullable=False),
            sa.Column("accuracy", sa.Float(), nullable=False),
            sa.Column("precision", sa.Float(), nullable=False),
            sa.Column("recall", sa.Float(), nullable=False),
            sa.Column("f1_score", sa.Float(), nullable=False),
            sa.Column("num_samples", sa.Integer(), nullable=False),
            sa.Column("evaluated_at", sa.DateTime(), nullable=True),
            sa.Column("participant_id", sa.String(length=100), nullable=True),
            sa.Column("meta_data", sa.JSON(), nullable=True),
            sa.PrimaryKeyConstraint("id"),
        )
        op.create_index(
            op.f("ix_federated_evaluations_evaluated_at"),
            "federated_evaluations",
            ["evaluated_at"],
            unique=False,
        )
        op.create_index(
            op.f("ix_federated_evaluations_id"),
            "federated_evaluations",
            ["id"],
            unique=False,
        )
        op.create_index(
            op.f("ix_federated_evaluations_model_id"),
            "federated_evaluations",
            ["model_id"],
            unique=False,
        )
        op.create_index(
            op.f("ix_federated_evaluations_participant_id"),
            "federated_evaluations",
            ["participant_id"],
            unique=False,
        )
        op.create_index(
            op.f("ix_federated_evaluations_round_id"),
            "federated_evaluations",
            ["round_id"],
            unique=False,
        )

    if not _table_exists(bind, "federated_global_models"):
        op.create_table(
            "federated_global_models",
            sa.Column("id", sa.Integer(), nullable=False),
            sa.Column("model_id", sa.String(length=100), nullable=False),
            sa.Column("model_type", sa.String(length=50), nullable=False),
            sa.Column("model_weights", sa.LargeBinary(), nullable=False),
            sa.Column("version", sa.Integer(), nullable=True),
            sa.Column("created_at", sa.DateTime(), nullable=True),
            sa.Column("updated_at", sa.DateTime(), nullable=True),
            sa.Column("is_active", sa.Boolean(), nullable=True),
            sa.Column("metrics", sa.JSON(), nullable=True),
            sa.Column("config", sa.JSON(), nullable=True),
            sa.PrimaryKeyConstraint("id"),
        )
        op.create_index(
            op.f("ix_federated_global_models_created_at"),
            "federated_global_models",
            ["created_at"],
            unique=False,
        )
        op.create_index(
            op.f("ix_federated_global_models_id"),
            "federated_global_models",
            ["id"],
            unique=False,
        )
        op.create_index(
            op.f("ix_federated_global_models_is_active"),
            "federated_global_models",
            ["is_active"],
            unique=False,
        )
        op.create_index(
            op.f("ix_federated_global_models_model_id"),
            "federated_global_models",
            ["model_id"],
            unique=True,
        )
        op.create_index(
            op.f("ix_federated_global_models_updated_at"),
            "federated_global_models",
            ["updated_at"],
            unique=False,
        )
        op.create_index(
            op.f("ix_federated_global_models_version"),
            "federated_global_models",
            ["version"],
            unique=False,
        )

    if not _table_exists(bind, "federated_idempotency"):
        op.create_table(
            "federated_idempotency",
            sa.Column("key", sa.String(length=128), nullable=False),
            sa.Column("round_id", sa.String(length=100), nullable=False),
            sa.Column(
                "created_at",
                sa.DateTime(timezone=True),
                server_default=sa.text("now()"),
                nullable=True,
            ),
            sa.PrimaryKeyConstraint("key"),
        )
        op.create_index(
            op.f("ix_federated_idempotency_round_id"),
            "federated_idempotency",
            ["round_id"],
            unique=False,
        )

    if not _table_exists(bind, "federated_models"):
        op.create_table(
            "federated_models",
            sa.Column("id", sa.Integer(), nullable=False),
            sa.Column("participant_id", sa.String(length=100), nullable=False),
            sa.Column("round_id", sa.String(length=100), nullable=True),
            sa.Column("model_weights", sa.LargeBinary(), nullable=False),
            sa.Column("num_samples", sa.Integer(), nullable=False),
            sa.Column("loss", sa.Float(), nullable=False),
            sa.Column("accuracy", sa.Float(), nullable=False),
            sa.Column("submitted_at", sa.DateTime(), nullable=True),
            sa.Column("is_aggregated", sa.Boolean(), nullable=True),
            sa.Column("aggregated_at", sa.DateTime(), nullable=True),
            sa.Column("meta_data", sa.JSON(), nullable=True),
            sa.PrimaryKeyConstraint("id"),
        )
        op.create_index(
            op.f("ix_federated_models_aggregated_at"),
            "federated_models",
            ["aggregated_at"],
            unique=False,
        )
        op.create_index(
            op.f("ix_federated_models_id"), "federated_models", ["id"], unique=False
        )
        op.create_index(
            op.f("ix_federated_models_is_aggregated"),
            "federated_models",
            ["is_aggregated"],
            unique=False,
        )
        op.create_index(
            op.f("ix_federated_models_participant_id"),
            "federated_models",
            ["participant_id"],
            unique=False,
        )
        op.create_index(
            op.f("ix_federated_models_round_id"),
            "federated_models",
            ["round_id"],
            unique=False,
        )
        op.create_index(
            op.f("ix_federated_models_submitted_at"),
            "federated_models",
            ["submitted_at"],
            unique=False,
        )

    if not _table_exists(bind, "federated_participants"):
        op.create_table(
            "federated_participants",
            sa.Column("id", sa.Integer(), nullable=False),
            sa.Column("participant_id", sa.String(length=100), nullable=False),
            sa.Column("name", sa.String(length=200), nullable=True),
            sa.Column("organization", sa.String(length=200), nullable=True),
            sa.Column("is_active", sa.Boolean(), nullable=True),
            sa.Column("joined_at", sa.DateTime(), nullable=True),
            sa.Column("last_seen", sa.DateTime(), nullable=True),
            sa.Column("total_contributions", sa.Integer(), nullable=True),
            sa.Column("total_samples", sa.Integer(), nullable=True),
            sa.Column("average_accuracy", sa.Float(), nullable=True),
            sa.Column("meta_data", sa.JSON(), nullable=True),
            sa.PrimaryKeyConstraint("id"),
        )
        op.create_index(
            op.f("ix_federated_participants_id"),
            "federated_participants",
            ["id"],
            unique=False,
        )
        op.create_index(
            op.f("ix_federated_participants_is_active"),
            "federated_participants",
            ["is_active"],
            unique=False,
        )
        op.create_index(
            op.f("ix_federated_participants_joined_at"),
            "federated_participants",
            ["joined_at"],
            unique=False,
        )
        op.create_index(
            op.f("ix_federated_participants_last_seen"),
            "federated_participants",
            ["last_seen"],
            unique=False,
        )
        op.create_index(
            op.f("ix_federated_participants_participant_id"),
            "federated_participants",
            ["participant_id"],
            unique=True,
        )

    if not _table_exists(bind, "federated_privacy_logs"):
        op.create_table(
            "federated_privacy_logs",
            sa.Column("id", sa.Integer(), nullable=False),
            sa.Column("participant_id", sa.String(length=100), nullable=False),
            sa.Column("round_id", sa.String(length=100), nullable=True),
            sa.Column("privacy_budget", sa.Float(), nullable=False),
            sa.Column("epsilon", sa.Float(), nullable=False),
            sa.Column("delta", sa.Float(), nullable=False),
            sa.Column("noise_added", sa.Float(), nullable=False),
            sa.Column("timestamp", sa.DateTime(), nullable=True),
            sa.Column("action", sa.String(length=50), nullable=False),
            sa.Column("meta_data", sa.JSON(), nullable=True),
            sa.PrimaryKeyConstraint("id"),
        )
        op.create_index(
            op.f("ix_federated_privacy_logs_id"),
            "federated_privacy_logs",
            ["id"],
            unique=False,
        )
        op.create_index(
            op.f("ix_federated_privacy_logs_participant_id"),
            "federated_privacy_logs",
            ["participant_id"],
            unique=False,
        )
        op.create_index(
            op.f("ix_federated_privacy_logs_round_id"),
            "federated_privacy_logs",
            ["round_id"],
            unique=False,
        )
        op.create_index(
            op.f("ix_federated_privacy_logs_timestamp"),
            "federated_privacy_logs",
            ["timestamp"],
            unique=False,
        )

    if not _table_exists(bind, "federated_rounds"):
        op.create_table(
            "federated_rounds",
            sa.Column("id", sa.Integer(), nullable=False),
            sa.Column("round_id", sa.String(length=100), nullable=False),
            sa.Column("status", sa.String(length=20), nullable=False),
            sa.Column("started_at", sa.DateTime(), nullable=True),
            sa.Column("completed_at", sa.DateTime(), nullable=True),
            sa.Column("num_participants", sa.Integer(), nullable=True),
            sa.Column("num_updates", sa.Integer(), nullable=True),
            sa.Column("aggregation_method", sa.String(length=50), nullable=False),
            sa.Column("config", sa.JSON(), nullable=True),
            sa.Column("metrics", sa.JSON(), nullable=True),
            sa.Column("error_message", sa.Text(), nullable=True),
            sa.PrimaryKeyConstraint("id"),
        )
        op.create_index(
            op.f("ix_federated_rounds_completed_at"),
            "federated_rounds",
            ["completed_at"],
            unique=False,
        )
        op.create_index(
            op.f("ix_federated_rounds_id"), "federated_rounds", ["id"], unique=False
        )
        op.create_index(
            op.f("ix_federated_rounds_round_id"),
            "federated_rounds",
            ["round_id"],
            unique=True,
        )
        op.create_index(
            op.f("ix_federated_rounds_started_at"),
            "federated_rounds",
            ["started_at"],
            unique=False,
        )
        op.create_index(
            op.f("ix_federated_rounds_status"),
            "federated_rounds",
            ["status"],
            unique=False,
        )

    if not _table_exists(bind, "service_api_keys"):
        op.create_table(
            "service_api_keys",
            sa.Column("id", sa.String(length=36), nullable=False),
            sa.Column("name", sa.String(length=200), nullable=False),
            sa.Column("key_prefix", sa.String(length=16), nullable=False),
            sa.Column("key_hash", sa.String(length=128), nullable=False),
            sa.Column("scopes", sa.JSON(), nullable=True),
            sa.Column("is_active", sa.Boolean(), nullable=False),
            sa.Column(
                "created_at",
                sa.DateTime(timezone=True),
                server_default=sa.text("now()"),
                nullable=True,
            ),
            sa.Column("last_used_at", sa.DateTime(timezone=True), nullable=True),
            sa.PrimaryKeyConstraint("id"),
        )
        op.create_index(
            op.f("ix_service_api_keys_key_prefix"),
            "service_api_keys",
            ["key_prefix"],
            unique=False,
        )

    if not _table_exists(bind, "tenants"):
        op.create_table(
            "tenants",
            sa.Column("id", sa.String(), nullable=False),
            sa.Column("name", sa.String(), nullable=False),
            sa.Column("is_active", sa.Boolean(), nullable=False),
            sa.Column("created_at", sa.DateTime(), nullable=False),
            sa.Column("updated_at", sa.DateTime(), nullable=False),
            sa.PrimaryKeyConstraint("id"),
        )
        op.create_index(op.f("ix_tenants_id"), "tenants", ["id"], unique=False)
        op.create_index(op.f("ix_tenants_name"), "tenants", ["name"], unique=True)

    if not _table_exists(bind, "user_activities"):
        op.create_table(
            "user_activities",
            sa.Column("id", sa.UUID(), nullable=False),
            sa.Column("user_id", sa.UUID(), nullable=False),
            sa.Column("activity_type", sa.String(length=100), nullable=False),
            sa.Column("description", sa.Text(), nullable=True),
            sa.Column("ip_address", sa.String(length=45), nullable=True),
            sa.Column("user_agent", sa.Text(), nullable=True),
            sa.Column("meta_data", sa.Text(), nullable=True),
            sa.Column(
                "created_at",
                sa.DateTime(timezone=True),
                server_default=sa.text("now()"),
                nullable=True,
            ),
            sa.PrimaryKeyConstraint("id"),
        )
        op.create_index(
            op.f("ix_user_activities_user_id"),
            "user_activities",
            ["user_id"],
            unique=False,
        )

    if not _table_exists(bind, "user_sessions"):
        op.create_table(
            "user_sessions",
            sa.Column("id", sa.UUID(), nullable=False),
            sa.Column("user_id", sa.UUID(), nullable=False),
            sa.Column("session_token", sa.String(length=255), nullable=False),
            sa.Column(
                "created_at",
                sa.DateTime(timezone=True),
                server_default=sa.text("now()"),
                nullable=True,
            ),
            sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("is_active", sa.Boolean(), nullable=False),
            sa.Column("ip_address", sa.String(length=45), nullable=True),
            sa.Column("user_agent", sa.Text(), nullable=True),
            sa.PrimaryKeyConstraint("id"),
        )
        op.create_index(
            op.f("ix_user_sessions_session_token"),
            "user_sessions",
            ["session_token"],
            unique=True,
        )
        op.create_index(
            op.f("ix_user_sessions_user_id"), "user_sessions", ["user_id"], unique=False
        )

    if not _table_exists(bind, "users"):
        op.create_table(
            "users",
            sa.Column("id", sa.UUID(), nullable=False),
            sa.Column("email", sa.String(length=255), nullable=False),
            sa.Column("name", sa.String(length=255), nullable=False),
            sa.Column("hashed_password", sa.String(length=255), nullable=False),
            sa.Column("role", sa.String(length=50), nullable=False),
            sa.Column("institution", sa.String(length=255), nullable=True),
            sa.Column("tenant_id", sa.String(), nullable=True),
            sa.Column("is_active", sa.Boolean(), nullable=False),
            sa.Column("is_verified", sa.Boolean(), nullable=False),
            sa.Column(
                "created_at",
                sa.DateTime(timezone=True),
                server_default=sa.text("now()"),
                nullable=True,
            ),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("last_login", sa.DateTime(timezone=True), nullable=True),
            sa.Column("preferences", sa.Text(), nullable=True),
            sa.ForeignKeyConstraint(
                ["tenant_id"],
                ["tenants.id"],
            ),
            sa.PrimaryKeyConstraint("id"),
        )
        op.create_index(op.f("ix_users_email"), "users", ["email"], unique=True)
        op.create_index(
            op.f("ix_users_tenant_id"), "users", ["tenant_id"], unique=False
        )

    if not _table_exists(bind, "analysis_runs"):
        op.create_table(
            "analysis_runs",
            sa.Column("id", sa.String(length=36), nullable=False),
            sa.Column("project_name", sa.String(length=200), nullable=False),
            sa.Column("description", sa.Text(), nullable=True),
            sa.Column("cancer_type", sa.String(length=50), nullable=True),
            sa.Column("investigator", sa.String(length=100), nullable=True),
            sa.Column("analysis_type", sa.String(length=50), nullable=False),
            sa.Column("configuration", sa.JSON(), nullable=True),
            sa.Column("expression_file_path", sa.String(length=500), nullable=True),
            sa.Column("clinical_file_path", sa.String(length=500), nullable=True),
            sa.Column("mutation_file_path", sa.String(length=500), nullable=True),
            sa.Column("sample_count", sa.Integer(), nullable=True),
            sa.Column("gene_count", sa.Integer(), nullable=True),
            sa.Column("status", sa.String(length=20), nullable=True),
            sa.Column("progress", sa.Float(), nullable=True),
            sa.Column("current_step", sa.String(length=100), nullable=True),
            sa.Column("error_message", sa.Text(), nullable=True),
            sa.Column(
                "created_at",
                sa.DateTime(timezone=True),
                server_default=sa.text("now()"),
                nullable=True,
            ),
            sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column(
                "estimated_completion", sa.DateTime(timezone=True), nullable=True
            ),
            sa.Column("results_summary", sa.JSON(), nullable=True),
            sa.Column("output_files", sa.JSON(), nullable=True),
            sa.Column("report_path", sa.String(length=500), nullable=True),
            sa.Column("processing_time_seconds", sa.Float(), nullable=True),
            sa.Column("memory_usage_mb", sa.Float(), nullable=True),
            sa.Column("cpu_usage_percent", sa.Float(), nullable=True),
            sa.Column("user_id", sa.UUID(), nullable=True),
            sa.Column("tenant_id", sa.String(), nullable=True),
            sa.ForeignKeyConstraint(
                ["tenant_id"],
                ["tenants.id"],
            ),
            sa.ForeignKeyConstraint(
                ["user_id"],
                ["users.id"],
            ),
            sa.PrimaryKeyConstraint("id"),
        )
        op.create_index(
            op.f("ix_analysis_runs_tenant_id"),
            "analysis_runs",
            ["tenant_id"],
            unique=False,
        )
        op.create_index(
            op.f("ix_analysis_runs_user_id"), "analysis_runs", ["user_id"], unique=False
        )

    if not _table_exists(bind, "audit_logs"):
        op.create_table(
            "audit_logs",
            sa.Column("id", sa.String(length=36), nullable=False),
            sa.Column("user_id", sa.UUID(), nullable=True),
            sa.Column("action", sa.String(length=80), nullable=False),
            sa.Column("resource", sa.String(length=120), nullable=True),
            sa.Column("detail", sa.JSON(), nullable=True),
            sa.Column("ip_address", sa.String(length=45), nullable=True),
            sa.Column(
                "created_at",
                sa.DateTime(timezone=True),
                server_default=sa.text("now()"),
                nullable=True,
            ),
            sa.ForeignKeyConstraint(
                ["user_id"],
                ["users.id"],
            ),
            sa.PrimaryKeyConstraint("id"),
        )
        op.create_index(
            op.f("ix_audit_logs_action"), "audit_logs", ["action"], unique=False
        )
        op.create_index(
            op.f("ix_audit_logs_created_at"), "audit_logs", ["created_at"], unique=False
        )
        op.create_index(
            op.f("ix_audit_logs_user_id"), "audit_logs", ["user_id"], unique=False
        )

    if not _table_exists(bind, "compliance_checklist_items"):
        op.create_table(
            "compliance_checklist_items",
            sa.Column("id", sa.String(length=36), nullable=False),
            sa.Column("tenant_id", sa.String(), nullable=True),
            sa.Column("framework", sa.String(length=32), nullable=False),
            sa.Column("control_code", sa.String(length=80), nullable=False),
            sa.Column("title", sa.String(length=255), nullable=False),
            sa.Column("owner_user_id", sa.UUID(), nullable=True),
            sa.Column("status", sa.String(length=20), nullable=False),
            sa.Column("evidence_link", sa.String(length=1024), nullable=True),
            sa.Column("notes", sa.Text(), nullable=True),
            sa.Column("due_date", sa.DateTime(timezone=True), nullable=True),
            sa.Column(
                "created_at",
                sa.DateTime(timezone=True),
                server_default=sa.text("now()"),
                nullable=True,
            ),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=True),
            sa.ForeignKeyConstraint(
                ["owner_user_id"],
                ["users.id"],
            ),
            sa.ForeignKeyConstraint(
                ["tenant_id"],
                ["tenants.id"],
            ),
            sa.PrimaryKeyConstraint("id"),
        )
        op.create_index(
            op.f("ix_compliance_checklist_items_control_code"),
            "compliance_checklist_items",
            ["control_code"],
            unique=False,
        )
        op.create_index(
            op.f("ix_compliance_checklist_items_created_at"),
            "compliance_checklist_items",
            ["created_at"],
            unique=False,
        )
        op.create_index(
            op.f("ix_compliance_checklist_items_framework"),
            "compliance_checklist_items",
            ["framework"],
            unique=False,
        )
        op.create_index(
            op.f("ix_compliance_checklist_items_owner_user_id"),
            "compliance_checklist_items",
            ["owner_user_id"],
            unique=False,
        )
        op.create_index(
            op.f("ix_compliance_checklist_items_tenant_id"),
            "compliance_checklist_items",
            ["tenant_id"],
            unique=False,
        )

    if not _table_exists(bind, "interpretation_snapshots"):
        op.create_table(
            "interpretation_snapshots",
            sa.Column("id", sa.String(length=36), nullable=False),
            sa.Column("user_id", sa.UUID(), nullable=False),
            sa.Column("run_id", sa.String(length=36), nullable=False),
            sa.Column("version", sa.Integer(), nullable=False),
            sa.Column("notes", sa.Text(), nullable=True),
            sa.Column("payload", sa.JSON(), nullable=False),
            sa.Column(
                "created_at",
                sa.DateTime(timezone=True),
                server_default=sa.text("now()"),
                nullable=True,
            ),
            sa.ForeignKeyConstraint(
                ["user_id"],
                ["users.id"],
            ),
            sa.PrimaryKeyConstraint("id"),
        )
        op.create_index(
            op.f("ix_interpretation_snapshots_created_at"),
            "interpretation_snapshots",
            ["created_at"],
            unique=False,
        )
        op.create_index(
            op.f("ix_interpretation_snapshots_run_id"),
            "interpretation_snapshots",
            ["run_id"],
            unique=False,
        )
        op.create_index(
            op.f("ix_interpretation_snapshots_user_id"),
            "interpretation_snapshots",
            ["user_id"],
            unique=False,
        )

    if not _table_exists(bind, "spark_jobs"):
        op.create_table(
            "spark_jobs",
            sa.Column("id", sa.String(length=36), nullable=False),
            sa.Column("user_id", sa.UUID(), nullable=True),
            sa.Column("tenant_id", sa.String(), nullable=True),
            sa.Column("app_path", sa.String(length=500), nullable=False),
            sa.Column("app_args", sa.JSON(), nullable=True),
            sa.Column("conf", sa.JSON(), nullable=True),
            sa.Column("retry_of_job_id", sa.String(length=36), nullable=True),
            sa.Column("pid", sa.Integer(), nullable=True),
            sa.Column("command", sa.Text(), nullable=True),
            sa.Column("status", sa.String(length=20), nullable=False),
            sa.Column(
                "submitted_at",
                sa.DateTime(timezone=True),
                server_default=sa.text("now()"),
                nullable=True,
            ),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("last_error", sa.Text(), nullable=True),
            sa.ForeignKeyConstraint(
                ["tenant_id"],
                ["tenants.id"],
            ),
            sa.ForeignKeyConstraint(
                ["user_id"],
                ["users.id"],
            ),
            sa.PrimaryKeyConstraint("id"),
        )
        op.create_index(op.f("ix_spark_jobs_pid"), "spark_jobs", ["pid"], unique=False)
        op.create_index(
            op.f("ix_spark_jobs_retry_of_job_id"),
            "spark_jobs",
            ["retry_of_job_id"],
            unique=False,
        )
        op.create_index(
            op.f("ix_spark_jobs_submitted_at"),
            "spark_jobs",
            ["submitted_at"],
            unique=False,
        )
        op.create_index(
            op.f("ix_spark_jobs_tenant_id"), "spark_jobs", ["tenant_id"], unique=False
        )
        op.create_index(
            op.f("ix_spark_jobs_user_id"), "spark_jobs", ["user_id"], unique=False
        )

    if not _table_exists(bind, "webhook_subscriptions"):
        op.create_table(
            "webhook_subscriptions",
            sa.Column("id", sa.String(length=36), nullable=False),
            sa.Column("user_id", sa.UUID(), nullable=False),
            sa.Column("url", sa.String(length=2048), nullable=False),
            sa.Column("secret", sa.String(length=255), nullable=True),
            sa.Column("events", sa.JSON(), nullable=True),
            sa.Column("is_active", sa.Boolean(), nullable=False),
            sa.Column(
                "created_at",
                sa.DateTime(timezone=True),
                server_default=sa.text("now()"),
                nullable=True,
            ),
            sa.ForeignKeyConstraint(
                ["user_id"],
                ["users.id"],
            ),
            sa.PrimaryKeyConstraint("id"),
        )
        op.create_index(
            op.f("ix_webhook_subscriptions_user_id"),
            "webhook_subscriptions",
            ["user_id"],
            unique=False,
        )

    if not _table_exists(bind, "biomarker_results"):
        op.create_table(
            "biomarker_results",
            sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
            sa.Column("run_id", sa.String(length=36), nullable=False),
            sa.Column("gene_symbol", sa.String(length=20), nullable=False),
            sa.Column("ensembl_id", sa.String(length=20), nullable=True),
            sa.Column("gene_name", sa.String(length=200), nullable=True),
            sa.Column("chromosome", sa.String(length=10), nullable=True),
            sa.Column("start_position", sa.Integer(), nullable=True),
            sa.Column("end_position", sa.Integer(), nullable=True),
            sa.Column("strand", sa.String(length=1), nullable=True),
            sa.Column("p_value", sa.Float(), nullable=True),
            sa.Column("adjusted_p_value", sa.Float(), nullable=True),
            sa.Column("log2_fold_change", sa.Float(), nullable=True),
            sa.Column("effect_size", sa.Float(), nullable=True),
            sa.Column("effect_size_type", sa.String(length=20), nullable=True),
            sa.Column("feature_importance", sa.Float(), nullable=True),
            sa.Column("selection_frequency", sa.Float(), nullable=True),
            sa.Column("model_performance", sa.JSON(), nullable=True),
            sa.Column("biomarker_type", sa.String(length=20), nullable=True),
            sa.Column("evidence_level", sa.String(length=20), nullable=True),
            sa.Column("confidence_score", sa.Float(), nullable=True),
            sa.Column("clinical_significance", sa.String(length=50), nullable=True),
            sa.Column("therapeutic_relevance", sa.Text(), nullable=True),
            sa.Column("prognostic_value", sa.Text(), nullable=True),
            sa.Column("validation_status", sa.String(length=20), nullable=True),
            sa.Column("external_validation", sa.JSON(), nullable=True),
            sa.Column("literature_support", sa.JSON(), nullable=True),
            sa.Column(
                "created_at",
                sa.DateTime(timezone=True),
                server_default=sa.text("now()"),
                nullable=True,
            ),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=True),
            sa.ForeignKeyConstraint(
                ["run_id"],
                ["analysis_runs.id"],
            ),
            sa.PrimaryKeyConstraint("id"),
        )

    if not _table_exists(bind, "clinical_data"):
        op.create_table(
            "clinical_data",
            sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
            sa.Column("run_id", sa.String(length=36), nullable=False),
            sa.Column("patient_id", sa.String(length=50), nullable=False),
            sa.Column("sample_id", sa.String(length=50), nullable=False),
            sa.Column("age", sa.Integer(), nullable=True),
            sa.Column("gender", sa.String(length=10), nullable=True),
            sa.Column("race", sa.String(length=50), nullable=True),
            sa.Column("ethnicity", sa.String(length=50), nullable=True),
            sa.Column("cancer_type", sa.String(length=100), nullable=True),
            sa.Column("cancer_subtype", sa.String(length=100), nullable=True),
            sa.Column("stage", sa.String(length=20), nullable=True),
            sa.Column("grade", sa.String(length=20), nullable=True),
            sa.Column("tumor_size", sa.Float(), nullable=True),
            sa.Column("lymph_node_status", sa.String(length=20), nullable=True),
            sa.Column("metastasis_status", sa.String(length=20), nullable=True),
            sa.Column("treatment_type", sa.String(length=100), nullable=True),
            sa.Column("treatment_response", sa.String(length=50), nullable=True),
            sa.Column("treatment_duration", sa.Float(), nullable=True),
            sa.Column("survival_status", sa.Boolean(), nullable=True),
            sa.Column("survival_time_months", sa.Float(), nullable=True),
            sa.Column("disease_free_survival_months", sa.Float(), nullable=True),
            sa.Column("progression_free_survival_months", sa.Float(), nullable=True),
            sa.Column("bmi", sa.Float(), nullable=True),
            sa.Column("smoking_status", sa.String(length=20), nullable=True),
            sa.Column("alcohol_consumption", sa.String(length=20), nullable=True),
            sa.Column("family_history", sa.Boolean(), nullable=True),
            sa.Column("lab_values", sa.JSON(), nullable=True),
            sa.Column("data_source", sa.String(length=100), nullable=True),
            sa.Column("collection_date", sa.DateTime(timezone=True), nullable=True),
            sa.Column(
                "created_at",
                sa.DateTime(timezone=True),
                server_default=sa.text("now()"),
                nullable=True,
            ),
            sa.ForeignKeyConstraint(
                ["run_id"],
                ["analysis_runs.id"],
            ),
            sa.PrimaryKeyConstraint("id"),
        )
        op.create_index(
            "idx_clinical_patient_sample",
            "clinical_data",
            ["patient_id", "sample_id"],
            unique=False,
        )
        op.create_index(
            "idx_clinical_run_patient",
            "clinical_data",
            ["run_id", "patient_id"],
            unique=False,
        )
        op.create_index(
            "idx_clinical_survival",
            "clinical_data",
            ["survival_status", "survival_time_months"],
            unique=False,
        )

    if not _table_exists(bind, "data_annotations"):
        op.create_table(
            "data_annotations",
            sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
            sa.Column("run_id", sa.String(length=36), nullable=False),
            sa.Column("annotation_type", sa.String(length=50), nullable=False),
            sa.Column("entity_id", sa.String(length=50), nullable=False),
            sa.Column("annotation_key", sa.String(length=100), nullable=False),
            sa.Column("annotation_value", sa.Text(), nullable=True),
            sa.Column("annotation_source", sa.String(length=100), nullable=True),
            sa.Column("confidence_score", sa.Float(), nullable=True),
            sa.Column("evidence_level", sa.String(length=20), nullable=True),
            sa.Column("meta_data", sa.JSON(), nullable=True),
            sa.Column(
                "created_at",
                sa.DateTime(timezone=True),
                server_default=sa.text("now()"),
                nullable=True,
            ),
            sa.Column("last_updated", sa.DateTime(timezone=True), nullable=True),
            sa.ForeignKeyConstraint(
                ["run_id"],
                ["analysis_runs.id"],
            ),
            sa.PrimaryKeyConstraint("id"),
        )
        op.create_index(
            "idx_annotation_entity",
            "data_annotations",
            ["entity_id", "annotation_type"],
            unique=False,
        )
        op.create_index(
            "idx_annotation_run_type",
            "data_annotations",
            ["run_id", "annotation_type"],
            unique=False,
        )

    if not _table_exists(bind, "data_processing_logs"):
        op.create_table(
            "data_processing_logs",
            sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
            sa.Column("run_id", sa.String(length=36), nullable=False),
            sa.Column("step_name", sa.String(length=100), nullable=False),
            sa.Column("step_order", sa.Integer(), nullable=True),
            sa.Column("status", sa.String(length=20), nullable=True),
            sa.Column("input_file", sa.String(length=500), nullable=True),
            sa.Column("output_file", sa.String(length=500), nullable=True),
            sa.Column("processing_time_seconds", sa.Float(), nullable=True),
            sa.Column("input_records", sa.Integer(), nullable=True),
            sa.Column("output_records", sa.Integer(), nullable=True),
            sa.Column("filtered_records", sa.Integer(), nullable=True),
            sa.Column("error_message", sa.Text(), nullable=True),
            sa.Column("error_details", sa.JSON(), nullable=True),
            sa.Column(
                "created_at",
                sa.DateTime(timezone=True),
                server_default=sa.text("now()"),
                nullable=True,
            ),
            sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
            sa.ForeignKeyConstraint(
                ["run_id"],
                ["analysis_runs.id"],
            ),
            sa.PrimaryKeyConstraint("id"),
        )

    if not _table_exists(bind, "data_quality_metrics"):
        op.create_table(
            "data_quality_metrics",
            sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
            sa.Column("run_id", sa.String(length=36), nullable=False),
            sa.Column("sample_id", sa.String(length=50), nullable=False),
            sa.Column("data_type", sa.String(length=20), nullable=False),
            sa.Column("total_features", sa.Integer(), nullable=True),
            sa.Column("detected_features", sa.Integer(), nullable=True),
            sa.Column("detection_rate", sa.Float(), nullable=True),
            sa.Column("mean_expression", sa.Float(), nullable=True),
            sa.Column("median_expression", sa.Float(), nullable=True),
            sa.Column("expression_variance", sa.Float(), nullable=True),
            sa.Column("missing_rate", sa.Float(), nullable=True),
            sa.Column("missing_features", sa.Integer(), nullable=True),
            sa.Column("is_outlier", sa.Boolean(), nullable=True),
            sa.Column("outlier_score", sa.Float(), nullable=True),
            sa.Column("outlier_reason", sa.String(length=200), nullable=True),
            sa.Column("quality_metrics", sa.JSON(), nullable=True),
            sa.Column(
                "created_at",
                sa.DateTime(timezone=True),
                server_default=sa.text("now()"),
                nullable=True,
            ),
            sa.ForeignKeyConstraint(
                ["run_id"],
                ["analysis_runs.id"],
            ),
            sa.PrimaryKeyConstraint("id"),
        )

    if not _table_exists(bind, "expression_data"):
        op.create_table(
            "expression_data",
            sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
            sa.Column("run_id", sa.String(length=36), nullable=False),
            sa.Column("gene_symbol", sa.String(length=20), nullable=False),
            sa.Column("ensembl_id", sa.String(length=20), nullable=True),
            sa.Column("gene_name", sa.String(length=200), nullable=True),
            sa.Column("chromosome", sa.String(length=10), nullable=True),
            sa.Column("start_position", sa.Integer(), nullable=True),
            sa.Column("end_position", sa.Integer(), nullable=True),
            sa.Column("strand", sa.String(length=1), nullable=True),
            sa.Column("sample_id", sa.String(length=50), nullable=False),
            sa.Column("patient_id", sa.String(length=50), nullable=True),
            sa.Column("raw_expression", sa.Float(), nullable=True),
            sa.Column("normalized_expression", sa.Float(), nullable=True),
            sa.Column("log2_expression", sa.Float(), nullable=True),
            sa.Column("tpm_expression", sa.Float(), nullable=True),
            sa.Column("fpkm_expression", sa.Float(), nullable=True),
            sa.Column("quality_score", sa.Float(), nullable=True),
            sa.Column("detection_p_value", sa.Float(), nullable=True),
            sa.Column("is_expressed", sa.Boolean(), nullable=True),
            sa.Column("data_source", sa.String(length=100), nullable=True),
            sa.Column("platform", sa.String(length=100), nullable=True),
            sa.Column(
                "created_at",
                sa.DateTime(timezone=True),
                server_default=sa.text("now()"),
                nullable=True,
            ),
            sa.ForeignKeyConstraint(
                ["run_id"],
                ["analysis_runs.id"],
            ),
            sa.PrimaryKeyConstraint("id"),
        )
        op.create_index(
            "idx_expression_gene_sample",
            "expression_data",
            ["gene_symbol", "sample_id"],
            unique=False,
        )
        op.create_index(
            "idx_expression_run_gene",
            "expression_data",
            ["run_id", "gene_symbol"],
            unique=False,
        )
        op.create_index(
            "idx_expression_run_sample",
            "expression_data",
            ["run_id", "sample_id"],
            unique=False,
        )

    if not _table_exists(bind, "methylation_data"):
        op.create_table(
            "methylation_data",
            sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
            sa.Column("run_id", sa.String(length=36), nullable=False),
            sa.Column("sample_id", sa.String(length=50), nullable=False),
            sa.Column("patient_id", sa.String(length=50), nullable=True),
            sa.Column("probe_id", sa.String(length=50), nullable=False),
            sa.Column("gene_symbol", sa.String(length=20), nullable=True),
            sa.Column("ensembl_id", sa.String(length=20), nullable=True),
            sa.Column("chromosome", sa.String(length=10), nullable=True),
            sa.Column("position", sa.Integer(), nullable=True),
            sa.Column("cpg_context", sa.String(length=20), nullable=True),
            sa.Column("beta_value", sa.Float(), nullable=True),
            sa.Column("m_value", sa.Float(), nullable=True),
            sa.Column("detection_p_value", sa.Float(), nullable=True),
            sa.Column("bead_count", sa.Integer(), nullable=True),
            sa.Column("quality_score", sa.Float(), nullable=True),
            sa.Column("annotations", sa.JSON(), nullable=True),
            sa.Column("data_source", sa.String(length=100), nullable=True),
            sa.Column("platform", sa.String(length=100), nullable=True),
            sa.Column(
                "created_at",
                sa.DateTime(timezone=True),
                server_default=sa.text("now()"),
                nullable=True,
            ),
            sa.ForeignKeyConstraint(
                ["run_id"],
                ["analysis_runs.id"],
            ),
            sa.PrimaryKeyConstraint("id"),
        )
        op.create_index(
            "idx_methylation_position",
            "methylation_data",
            ["chromosome", "position"],
            unique=False,
        )
        op.create_index(
            "idx_methylation_probe_sample",
            "methylation_data",
            ["probe_id", "sample_id"],
            unique=False,
        )
        op.create_index(
            "idx_methylation_run_gene",
            "methylation_data",
            ["run_id", "gene_symbol"],
            unique=False,
        )

    if not _table_exists(bind, "model_results"):
        op.create_table(
            "model_results",
            sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
            sa.Column("run_id", sa.String(length=36), nullable=False),
            sa.Column("model_type", sa.String(length=50), nullable=False),
            sa.Column("model_name", sa.String(length=100), nullable=True),
            sa.Column("model_parameters", sa.JSON(), nullable=True),
            sa.Column("training_auc", sa.Float(), nullable=True),
            sa.Column("validation_auc", sa.Float(), nullable=True),
            sa.Column("test_auc", sa.Float(), nullable=True),
            sa.Column("accuracy", sa.Float(), nullable=True),
            sa.Column("precision", sa.Float(), nullable=True),
            sa.Column("recall", sa.Float(), nullable=True),
            sa.Column("f1_score", sa.Float(), nullable=True),
            sa.Column("cv_scores", sa.JSON(), nullable=True),
            sa.Column("cv_mean", sa.Float(), nullable=True),
            sa.Column("cv_std", sa.Float(), nullable=True),
            sa.Column("feature_importance", sa.JSON(), nullable=True),
            sa.Column("top_features", sa.JSON(), nullable=True),
            sa.Column("shap_values", sa.JSON(), nullable=True),
            sa.Column("permutation_importance", sa.JSON(), nullable=True),
            sa.Column("model_file_path", sa.String(length=500), nullable=True),
            sa.Column("model_size_mb", sa.Float(), nullable=True),
            sa.Column("training_time_seconds", sa.Float(), nullable=True),
            sa.Column(
                "created_at",
                sa.DateTime(timezone=True),
                server_default=sa.text("now()"),
                nullable=True,
            ),
            sa.ForeignKeyConstraint(
                ["run_id"],
                ["analysis_runs.id"],
            ),
            sa.PrimaryKeyConstraint("id"),
        )

    if not _table_exists(bind, "mutation_data"):
        op.create_table(
            "mutation_data",
            sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
            sa.Column("run_id", sa.String(length=36), nullable=False),
            sa.Column("sample_id", sa.String(length=50), nullable=False),
            sa.Column("patient_id", sa.String(length=50), nullable=True),
            sa.Column("gene_symbol", sa.String(length=20), nullable=False),
            sa.Column("ensembl_id", sa.String(length=20), nullable=True),
            sa.Column("chromosome", sa.String(length=10), nullable=True),
            sa.Column("position", sa.Integer(), nullable=True),
            sa.Column("reference_allele", sa.String(length=200), nullable=True),
            sa.Column("alternate_allele", sa.String(length=200), nullable=True),
            sa.Column("mutation_type", sa.String(length=50), nullable=True),
            sa.Column("variant_type", sa.String(length=50), nullable=True),
            sa.Column("amino_acid_change", sa.String(length=200), nullable=True),
            sa.Column("protein_position", sa.Integer(), nullable=True),
            sa.Column("variant_allele_frequency", sa.Float(), nullable=True),
            sa.Column("read_depth", sa.Integer(), nullable=True),
            sa.Column("alternate_reads", sa.Integer(), nullable=True),
            sa.Column("reference_reads", sa.Integer(), nullable=True),
            sa.Column("clinical_significance", sa.String(length=50), nullable=True),
            sa.Column("cosmic_id", sa.String(length=20), nullable=True),
            sa.Column("clinvar_id", sa.String(length=20), nullable=True),
            sa.Column("annotations", sa.JSON(), nullable=True),
            sa.Column("data_source", sa.String(length=100), nullable=True),
            sa.Column("sequencing_platform", sa.String(length=100), nullable=True),
            sa.Column(
                "created_at",
                sa.DateTime(timezone=True),
                server_default=sa.text("now()"),
                nullable=True,
            ),
            sa.ForeignKeyConstraint(
                ["run_id"],
                ["analysis_runs.id"],
            ),
            sa.PrimaryKeyConstraint("id"),
        )
        op.create_index(
            "idx_mutation_gene_sample",
            "mutation_data",
            ["gene_symbol", "sample_id"],
            unique=False,
        )
        op.create_index(
            "idx_mutation_position",
            "mutation_data",
            ["chromosome", "position"],
            unique=False,
        )
        op.create_index(
            "idx_mutation_run_gene",
            "mutation_data",
            ["run_id", "gene_symbol"],
            unique=False,
        )

    if not _table_exists(bind, "protein_data"):
        op.create_table(
            "protein_data",
            sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
            sa.Column("run_id", sa.String(length=36), nullable=False),
            sa.Column("sample_id", sa.String(length=50), nullable=False),
            sa.Column("patient_id", sa.String(length=50), nullable=True),
            sa.Column("protein_symbol", sa.String(length=20), nullable=False),
            sa.Column("protein_name", sa.String(length=200), nullable=True),
            sa.Column("uniprot_id", sa.String(length=20), nullable=True),
            sa.Column("raw_expression", sa.Float(), nullable=True),
            sa.Column("normalized_expression", sa.Float(), nullable=True),
            sa.Column("log2_expression", sa.Float(), nullable=True),
            sa.Column("quality_score", sa.Float(), nullable=True),
            sa.Column("detection_p_value", sa.Float(), nullable=True),
            sa.Column("is_detected", sa.Boolean(), nullable=True),
            sa.Column("annotations", sa.JSON(), nullable=True),
            sa.Column("data_source", sa.String(length=100), nullable=True),
            sa.Column("platform", sa.String(length=100), nullable=True),
            sa.Column(
                "created_at",
                sa.DateTime(timezone=True),
                server_default=sa.text("now()"),
                nullable=True,
            ),
            sa.ForeignKeyConstraint(
                ["run_id"],
                ["analysis_runs.id"],
            ),
            sa.PrimaryKeyConstraint("id"),
        )
        op.create_index(
            "idx_protein_run_symbol",
            "protein_data",
            ["run_id", "protein_symbol"],
            unique=False,
        )
        op.create_index(
            "idx_protein_symbol_sample",
            "protein_data",
            ["protein_symbol", "sample_id"],
            unique=False,
        )

    if not _table_exists(bind, "run_artifacts"):
        op.create_table(
            "run_artifacts",
            sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
            sa.Column("run_id", sa.String(length=36), nullable=False),
            sa.Column("artifact_type", sa.String(length=50), nullable=False),
            sa.Column("artifact_name", sa.String(length=200), nullable=False),
            sa.Column("file_path", sa.String(length=500), nullable=False),
            sa.Column("file_size_mb", sa.Float(), nullable=True),
            sa.Column("mime_type", sa.String(length=100), nullable=True),
            sa.Column("description", sa.Text(), nullable=True),
            sa.Column("tags", sa.JSON(), nullable=True),
            sa.Column("meta_data", sa.JSON(), nullable=True),
            sa.Column(
                "created_at",
                sa.DateTime(timezone=True),
                server_default=sa.text("now()"),
                nullable=True,
            ),
            sa.Column("last_accessed", sa.DateTime(timezone=True), nullable=True),
            sa.ForeignKeyConstraint(
                ["run_id"],
                ["analysis_runs.id"],
            ),
            sa.PrimaryKeyConstraint("id"),
        )

    if not _table_exists(bind, "run_configurations"):
        op.create_table(
            "run_configurations",
            sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
            sa.Column("run_id", sa.String(length=36), nullable=False),
            sa.Column("preprocessing_config", sa.JSON(), nullable=True),
            sa.Column("statistical_config", sa.JSON(), nullable=True),
            sa.Column("ml_config", sa.JSON(), nullable=True),
            sa.Column("validation_config", sa.JSON(), nullable=True),
            sa.Column("annotation_config", sa.JSON(), nullable=True),
            sa.Column("output_config", sa.JSON(), nullable=True),
            sa.Column("config_version", sa.String(length=20), nullable=True),
            sa.Column(
                "created_at",
                sa.DateTime(timezone=True),
                server_default=sa.text("now()"),
                nullable=True,
            ),
            sa.ForeignKeyConstraint(
                ["run_id"],
                ["analysis_runs.id"],
            ),
            sa.PrimaryKeyConstraint("id"),
        )

    if not _table_exists(bind, "run_logs"):
        op.create_table(
            "run_logs",
            sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
            sa.Column("run_id", sa.String(length=36), nullable=False),
            sa.Column(
                "timestamp",
                sa.DateTime(timezone=True),
                server_default=sa.text("now()"),
                nullable=True,
            ),
            sa.Column("level", sa.String(length=20), nullable=True),
            sa.Column("message", sa.Text(), nullable=False),
            sa.Column("step", sa.String(length=100), nullable=True),
            sa.Column("meta_data", sa.JSON(), nullable=True),
            sa.ForeignKeyConstraint(
                ["run_id"],
                ["analysis_runs.id"],
            ),
            sa.PrimaryKeyConstraint("id"),
        )

    if not _table_exists(bind, "run_metrics"):
        op.create_table(
            "run_metrics",
            sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
            sa.Column("run_id", sa.String(length=36), nullable=False),
            sa.Column(
                "timestamp",
                sa.DateTime(timezone=True),
                server_default=sa.text("now()"),
                nullable=True,
            ),
            sa.Column("cpu_usage_percent", sa.Float(), nullable=True),
            sa.Column("memory_usage_mb", sa.Float(), nullable=True),
            sa.Column("disk_usage_mb", sa.Float(), nullable=True),
            sa.Column("network_io_mb", sa.Float(), nullable=True),
            sa.Column("step_name", sa.String(length=100), nullable=True),
            sa.Column("step_progress", sa.Float(), nullable=True),
            sa.Column("step_duration_seconds", sa.Float(), nullable=True),
            sa.Column("custom_metrics", sa.JSON(), nullable=True),
            sa.ForeignKeyConstraint(
                ["run_id"],
                ["analysis_runs.id"],
            ),
            sa.PrimaryKeyConstraint("id"),
        )

    if not _table_exists(bind, "biomarker_annotations"):
        op.create_table(
            "biomarker_annotations",
            sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
            sa.Column("biomarker_result_id", sa.Integer(), nullable=False),
            sa.Column("database", sa.String(length=50), nullable=False),
            sa.Column("annotation_type", sa.String(length=50), nullable=True),
            sa.Column("annotation_id", sa.String(length=100), nullable=True),
            sa.Column("annotation_value", sa.Text(), nullable=True),
            sa.Column("confidence_score", sa.Float(), nullable=True),
            sa.Column("source_url", sa.String(length=500), nullable=True),
            sa.Column("last_updated", sa.DateTime(timezone=True), nullable=True),
            sa.Column(
                "created_at",
                sa.DateTime(timezone=True),
                server_default=sa.text("now()"),
                nullable=True,
            ),
            sa.Column("meta_data", sa.JSON(), nullable=True),
            sa.ForeignKeyConstraint(
                ["biomarker_result_id"],
                ["biomarker_results.id"],
            ),
            sa.PrimaryKeyConstraint("id"),
        )

    if not _table_exists(bind, "literature_evidence"):
        op.create_table(
            "literature_evidence",
            sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
            sa.Column("biomarker_result_id", sa.Integer(), nullable=False),
            sa.Column("pubmed_id", sa.String(length=20), nullable=True),
            sa.Column("title", sa.Text(), nullable=True),
            sa.Column("authors", sa.Text(), nullable=True),
            sa.Column("journal", sa.String(length=200), nullable=True),
            sa.Column("publication_date", sa.DateTime(timezone=True), nullable=True),
            sa.Column("evidence_type", sa.String(length=50), nullable=True),
            sa.Column("cancer_type", sa.String(length=100), nullable=True),
            sa.Column("sample_size", sa.Integer(), nullable=True),
            sa.Column("evidence_strength", sa.String(length=20), nullable=True),
            sa.Column("finding_summary", sa.Text(), nullable=True),
            sa.Column("statistical_significance", sa.Boolean(), nullable=True),
            sa.Column("effect_direction", sa.String(length=20), nullable=True),
            sa.Column("clinical_relevance", sa.Text(), nullable=True),
            sa.Column("relevance_score", sa.Float(), nullable=True),
            sa.Column(
                "created_at",
                sa.DateTime(timezone=True),
                server_default=sa.text("now()"),
                nullable=True,
            ),
            sa.ForeignKeyConstraint(
                ["biomarker_result_id"],
                ["biomarker_results.id"],
            ),
            sa.PrimaryKeyConstraint("id"),
        )

    if not _table_exists(bind, "pathway_enrichments"):
        op.create_table(
            "pathway_enrichments",
            sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
            sa.Column("biomarker_result_id", sa.Integer(), nullable=False),
            sa.Column("pathway_id", sa.String(length=50), nullable=False),
            sa.Column("pathway_name", sa.String(length=200), nullable=False),
            sa.Column("pathway_database", sa.String(length=50), nullable=True),
            sa.Column("enrichment_score", sa.Float(), nullable=True),
            sa.Column("p_value", sa.Float(), nullable=True),
            sa.Column("adjusted_p_value", sa.Float(), nullable=True),
            sa.Column("odds_ratio", sa.Float(), nullable=True),
            sa.Column("confidence_interval_lower", sa.Float(), nullable=True),
            sa.Column("confidence_interval_upper", sa.Float(), nullable=True),
            sa.Column("genes_in_pathway", sa.Integer(), nullable=True),
            sa.Column("significant_genes", sa.Integer(), nullable=True),
            sa.Column("gene_list", sa.JSON(), nullable=True),
            sa.Column("enrichment_plot_data", sa.JSON(), nullable=True),
            sa.Column(
                "created_at",
                sa.DateTime(timezone=True),
                server_default=sa.text("now()"),
                nullable=True,
            ),
            sa.ForeignKeyConstraint(
                ["biomarker_result_id"],
                ["biomarker_results.id"],
            ),
            sa.PrimaryKeyConstraint("id"),
        )

    if not _table_exists(bind, "survival_analyses"):
        op.create_table(
            "survival_analyses",
            sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
            sa.Column("biomarker_result_id", sa.Integer(), nullable=False),
            sa.Column("endpoint_type", sa.String(length=50), nullable=True),
            sa.Column("hazard_ratio", sa.Float(), nullable=True),
            sa.Column("hazard_ratio_ci_lower", sa.Float(), nullable=True),
            sa.Column("hazard_ratio_ci_upper", sa.Float(), nullable=True),
            sa.Column("p_value", sa.Float(), nullable=True),
            sa.Column("concordance_index", sa.Float(), nullable=True),
            sa.Column("median_survival_high", sa.Float(), nullable=True),
            sa.Column("median_survival_low", sa.Float(), nullable=True),
            sa.Column("logrank_p_value", sa.Float(), nullable=True),
            sa.Column("risk_groups", sa.JSON(), nullable=True),
            sa.Column("cutoff_value", sa.Float(), nullable=True),
            sa.Column("survival_plot_data", sa.JSON(), nullable=True),
            sa.Column(
                "created_at",
                sa.DateTime(timezone=True),
                server_default=sa.text("now()"),
                nullable=True,
            ),
            sa.ForeignKeyConstraint(
                ["biomarker_result_id"],
                ["biomarker_results.id"],
            ),
            sa.PrimaryKeyConstraint("id"),
        )


def downgrade() -> None:
    """Reverse migration."""
    bind = op.get_bind()

    if _table_exists(bind, "survival_analyses"):
        op.drop_table("survival_analyses")

    if _table_exists(bind, "pathway_enrichments"):
        op.drop_table("pathway_enrichments")

    if _table_exists(bind, "literature_evidence"):
        op.drop_table("literature_evidence")

    if _table_exists(bind, "biomarker_annotations"):
        op.drop_table("biomarker_annotations")

    if _table_exists(bind, "run_metrics"):
        op.drop_table("run_metrics")

    if _table_exists(bind, "run_logs"):
        op.drop_table("run_logs")

    if _table_exists(bind, "run_configurations"):
        op.drop_table("run_configurations")

    if _table_exists(bind, "run_artifacts"):
        op.drop_table("run_artifacts")

    if _table_exists(bind, "protein_data"):
        op.drop_index("idx_protein_symbol_sample", table_name="protein_data")
        op.drop_index("idx_protein_run_symbol", table_name="protein_data")
        op.drop_table("protein_data")

    if _table_exists(bind, "mutation_data"):
        op.drop_index("idx_mutation_run_gene", table_name="mutation_data")
        op.drop_index("idx_mutation_position", table_name="mutation_data")
        op.drop_index("idx_mutation_gene_sample", table_name="mutation_data")
        op.drop_table("mutation_data")

    if _table_exists(bind, "model_results"):
        op.drop_table("model_results")

    if _table_exists(bind, "methylation_data"):
        op.drop_index("idx_methylation_run_gene", table_name="methylation_data")
        op.drop_index("idx_methylation_probe_sample", table_name="methylation_data")
        op.drop_index("idx_methylation_position", table_name="methylation_data")
        op.drop_table("methylation_data")

    if _table_exists(bind, "expression_data"):
        op.drop_index("idx_expression_run_sample", table_name="expression_data")
        op.drop_index("idx_expression_run_gene", table_name="expression_data")
        op.drop_index("idx_expression_gene_sample", table_name="expression_data")
        op.drop_table("expression_data")

    if _table_exists(bind, "data_quality_metrics"):
        op.drop_table("data_quality_metrics")

    if _table_exists(bind, "data_processing_logs"):
        op.drop_table("data_processing_logs")

    if _table_exists(bind, "data_annotations"):
        op.drop_index("idx_annotation_run_type", table_name="data_annotations")
        op.drop_index("idx_annotation_entity", table_name="data_annotations")
        op.drop_table("data_annotations")

    if _table_exists(bind, "clinical_data"):
        op.drop_index("idx_clinical_survival", table_name="clinical_data")
        op.drop_index("idx_clinical_run_patient", table_name="clinical_data")
        op.drop_index("idx_clinical_patient_sample", table_name="clinical_data")
        op.drop_table("clinical_data")

    if _table_exists(bind, "biomarker_results"):
        op.drop_table("biomarker_results")

    if _table_exists(bind, "webhook_subscriptions"):
        op.drop_index(
            op.f("ix_webhook_subscriptions_user_id"), table_name="webhook_subscriptions"
        )
        op.drop_table("webhook_subscriptions")

    if _table_exists(bind, "spark_jobs"):
        op.drop_index(op.f("ix_spark_jobs_user_id"), table_name="spark_jobs")
        op.drop_index(op.f("ix_spark_jobs_tenant_id"), table_name="spark_jobs")
        op.drop_index(op.f("ix_spark_jobs_submitted_at"), table_name="spark_jobs")
        op.drop_index(op.f("ix_spark_jobs_retry_of_job_id"), table_name="spark_jobs")
        op.drop_index(op.f("ix_spark_jobs_pid"), table_name="spark_jobs")
        op.drop_table("spark_jobs")

    if _table_exists(bind, "interpretation_snapshots"):
        op.drop_index(
            op.f("ix_interpretation_snapshots_user_id"),
            table_name="interpretation_snapshots",
        )
        op.drop_index(
            op.f("ix_interpretation_snapshots_run_id"),
            table_name="interpretation_snapshots",
        )
        op.drop_index(
            op.f("ix_interpretation_snapshots_created_at"),
            table_name="interpretation_snapshots",
        )
        op.drop_table("interpretation_snapshots")

    if _table_exists(bind, "compliance_checklist_items"):
        op.drop_index(
            op.f("ix_compliance_checklist_items_tenant_id"),
            table_name="compliance_checklist_items",
        )
        op.drop_index(
            op.f("ix_compliance_checklist_items_owner_user_id"),
            table_name="compliance_checklist_items",
        )
        op.drop_index(
            op.f("ix_compliance_checklist_items_framework"),
            table_name="compliance_checklist_items",
        )
        op.drop_index(
            op.f("ix_compliance_checklist_items_created_at"),
            table_name="compliance_checklist_items",
        )
        op.drop_index(
            op.f("ix_compliance_checklist_items_control_code"),
            table_name="compliance_checklist_items",
        )
        op.drop_table("compliance_checklist_items")

    if _table_exists(bind, "audit_logs"):
        op.drop_index(op.f("ix_audit_logs_user_id"), table_name="audit_logs")
        op.drop_index(op.f("ix_audit_logs_created_at"), table_name="audit_logs")
        op.drop_index(op.f("ix_audit_logs_action"), table_name="audit_logs")
        op.drop_table("audit_logs")

    if _table_exists(bind, "analysis_runs"):
        op.drop_index(op.f("ix_analysis_runs_user_id"), table_name="analysis_runs")
        op.drop_index(op.f("ix_analysis_runs_tenant_id"), table_name="analysis_runs")
        op.drop_table("analysis_runs")

    if _table_exists(bind, "users"):
        op.drop_index(op.f("ix_users_tenant_id"), table_name="users")
        op.drop_index(op.f("ix_users_email"), table_name="users")
        op.drop_table("users")

    if _table_exists(bind, "user_sessions"):
        op.drop_index(op.f("ix_user_sessions_user_id"), table_name="user_sessions")
        op.drop_index(
            op.f("ix_user_sessions_session_token"), table_name="user_sessions"
        )
        op.drop_table("user_sessions")

    if _table_exists(bind, "user_activities"):
        op.drop_index(op.f("ix_user_activities_user_id"), table_name="user_activities")
        op.drop_table("user_activities")

    if _table_exists(bind, "tenants"):
        op.drop_index(op.f("ix_tenants_name"), table_name="tenants")
        op.drop_index(op.f("ix_tenants_id"), table_name="tenants")
        op.drop_table("tenants")

    if _table_exists(bind, "service_api_keys"):
        op.drop_index(
            op.f("ix_service_api_keys_key_prefix"), table_name="service_api_keys"
        )
        op.drop_table("service_api_keys")

    if _table_exists(bind, "federated_rounds"):
        op.drop_index(op.f("ix_federated_rounds_status"), table_name="federated_rounds")
        op.drop_index(
            op.f("ix_federated_rounds_started_at"), table_name="federated_rounds"
        )
        op.drop_index(
            op.f("ix_federated_rounds_round_id"), table_name="federated_rounds"
        )
        op.drop_index(op.f("ix_federated_rounds_id"), table_name="federated_rounds")
        op.drop_index(
            op.f("ix_federated_rounds_completed_at"), table_name="federated_rounds"
        )
        op.drop_table("federated_rounds")

    if _table_exists(bind, "federated_privacy_logs"):
        op.drop_index(
            op.f("ix_federated_privacy_logs_timestamp"),
            table_name="federated_privacy_logs",
        )
        op.drop_index(
            op.f("ix_federated_privacy_logs_round_id"),
            table_name="federated_privacy_logs",
        )
        op.drop_index(
            op.f("ix_federated_privacy_logs_participant_id"),
            table_name="federated_privacy_logs",
        )
        op.drop_index(
            op.f("ix_federated_privacy_logs_id"), table_name="federated_privacy_logs"
        )
        op.drop_table("federated_privacy_logs")

    if _table_exists(bind, "federated_participants"):
        op.drop_index(
            op.f("ix_federated_participants_participant_id"),
            table_name="federated_participants",
        )
        op.drop_index(
            op.f("ix_federated_participants_last_seen"),
            table_name="federated_participants",
        )
        op.drop_index(
            op.f("ix_federated_participants_joined_at"),
            table_name="federated_participants",
        )
        op.drop_index(
            op.f("ix_federated_participants_is_active"),
            table_name="federated_participants",
        )
        op.drop_index(
            op.f("ix_federated_participants_id"), table_name="federated_participants"
        )
        op.drop_table("federated_participants")

    if _table_exists(bind, "federated_models"):
        op.drop_index(
            op.f("ix_federated_models_submitted_at"), table_name="federated_models"
        )
        op.drop_index(
            op.f("ix_federated_models_round_id"), table_name="federated_models"
        )
        op.drop_index(
            op.f("ix_federated_models_participant_id"), table_name="federated_models"
        )
        op.drop_index(
            op.f("ix_federated_models_is_aggregated"), table_name="federated_models"
        )
        op.drop_index(op.f("ix_federated_models_id"), table_name="federated_models")
        op.drop_index(
            op.f("ix_federated_models_aggregated_at"), table_name="federated_models"
        )
        op.drop_table("federated_models")

    if _table_exists(bind, "federated_idempotency"):
        op.drop_index(
            op.f("ix_federated_idempotency_round_id"),
            table_name="federated_idempotency",
        )
        op.drop_table("federated_idempotency")

    if _table_exists(bind, "federated_global_models"):
        op.drop_index(
            op.f("ix_federated_global_models_version"),
            table_name="federated_global_models",
        )
        op.drop_index(
            op.f("ix_federated_global_models_updated_at"),
            table_name="federated_global_models",
        )
        op.drop_index(
            op.f("ix_federated_global_models_model_id"),
            table_name="federated_global_models",
        )
        op.drop_index(
            op.f("ix_federated_global_models_is_active"),
            table_name="federated_global_models",
        )
        op.drop_index(
            op.f("ix_federated_global_models_id"), table_name="federated_global_models"
        )
        op.drop_index(
            op.f("ix_federated_global_models_created_at"),
            table_name="federated_global_models",
        )
        op.drop_table("federated_global_models")

    if _table_exists(bind, "federated_evaluations"):
        op.drop_index(
            op.f("ix_federated_evaluations_round_id"),
            table_name="federated_evaluations",
        )
        op.drop_index(
            op.f("ix_federated_evaluations_participant_id"),
            table_name="federated_evaluations",
        )
        op.drop_index(
            op.f("ix_federated_evaluations_model_id"),
            table_name="federated_evaluations",
        )
        op.drop_index(
            op.f("ix_federated_evaluations_id"), table_name="federated_evaluations"
        )
        op.drop_index(
            op.f("ix_federated_evaluations_evaluated_at"),
            table_name="federated_evaluations",
        )
        op.drop_table("federated_evaluations")

    if _table_exists(bind, "federated_communication_logs"):
        op.drop_index(
            op.f("ix_federated_communication_logs_timestamp"),
            table_name="federated_communication_logs",
        )
        op.drop_index(
            op.f("ix_federated_communication_logs_round_id"),
            table_name="federated_communication_logs",
        )
        op.drop_index(
            op.f("ix_federated_communication_logs_participant_id"),
            table_name="federated_communication_logs",
        )
        op.drop_index(
            op.f("ix_federated_communication_logs_id"),
            table_name="federated_communication_logs",
        )
        op.drop_table("federated_communication_logs")
