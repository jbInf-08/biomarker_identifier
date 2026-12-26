"""Alembic environment (sync SQLAlchemy)."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from logging.config import fileConfig

from alembic import context
from sqlalchemy import create_engine, pool

from app.core.config import settings
from app.core.database import Base

# Every module that maps tables onto ``Base`` must be imported before
# ``Base.metadata`` is read, or autogenerate sees an incomplete schema and
# silently proposes to drop whatever it cannot see.
#
# ``app.models.__init__`` imports only biomarker_model, data_model and
# run_model -- 19 of the 40 tables. Importing the package alone therefore left
# users, tenants, the federated tables and everything in platform_models out of
# the metadata, which is how the baseline came to create nothing while later
# revisions declared foreign keys to tenants.id and users.id.
#
# ``app.models.clinical`` and ``app.models.monitoring`` are deliberately absent:
# each calls ``declarative_base()`` itself, so their tables belong to a
# different MetaData and cannot be reached from here. They also both define
# ``audit_logs``, which platform_models already maps onto this Base, so they
# cannot simply be pointed at it either.
from app.models import (  # noqa: F401  (imported for the side effect on Base.metadata)
    biomarker_model,
    data_model,
    federated,
    platform_models,
    run_model,
    tenant_model,
    user_model,
)

config = context.config
if config.config_file_name is not None:
    fileConfig(config.config_file_name)

target_metadata = Base.metadata


def run_migrations_offline() -> None:
    url = settings.DATABASE_URL
    context.configure(
        url=url,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
    )

    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    connectable = create_engine(
        settings.DATABASE_URL,
        poolclass=pool.NullPool,
    )

    with connectable.connect() as connection:
        context.configure(connection=connection, target_metadata=target_metadata)

        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
