#!/usr/bin/env python
"""Assert that the migrated database matches the ORM.

Run this straight after ``alembic upgrade head``. It is the check the migration
history had been missing: the baseline revision created no tables at all, every
later revision declared foreign keys against tables nothing created, and CI
papered over the resulting failure with a ``create_all`` fallback -- so the test
suite ran against a schema the migrations had never built, and the divergence
stayed invisible.

The comparison is Alembic's own autogenerate diff, which covers columns, types,
indexes and constraints. An earlier version compared table names alone and
reported success while five indexes the models declare were absent from the
schema the migrations build; ``create_all`` had always supplied them.

Exits non-zero, naming what differs, when the two disagree.
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import sqlalchemy as sa  # noqa: E402

from alembic.autogenerate import compare_metadata  # noqa: E402
from alembic.migration import MigrationContext  # noqa: E402
from app.core.database import Base, engine  # noqa: E402

# Imported for the side effect on Base.metadata; app.models.__init__ imports
# only three of them, which is how the schema came to be incomplete.
from app.models import (  # noqa: E402,F401
    biomarker_model,
    data_model,
    federated,
    platform_models,
    run_model,
    tenant_model,
    user_model,
)


def _describe(diff) -> str:
    """Render one autogenerate diff entry as a single readable line."""
    kind = diff[0]
    if kind in ("add_table", "remove_table"):
        return f"{kind}: {diff[1].name}"
    if kind in ("add_column", "remove_column"):
        return f"{kind}: {diff[2]}.{diff[3].name}"
    if kind in (
        "add_index",
        "remove_index",
        "add_constraint",
        "remove_constraint",
        "add_fk",
        "remove_fk",
    ):
        obj = diff[1]
        table = getattr(getattr(obj, "table", None), "name", "?")
        return f"{kind}: {getattr(obj, 'name', obj)} on {table}"
    if kind.startswith("modify_"):
        # (kind, schema, table, column, options, old, new)
        return f"{kind}: {diff[2]}.{diff[3]}  {diff[5]!r} -> {diff[6]!r}"
    return f"{kind}: {diff[1:]}"


def main() -> int:
    with engine.connect() as connection:
        context = MigrationContext.configure(connection)
        diffs = compare_metadata(context, Base.metadata)

    # Column-level differences arrive as a nested list of entries.
    flat = []
    for diff in diffs:
        flat.extend(diff if isinstance(diff, list) else [diff])

    if flat:
        print(
            f"ERROR: the migrated schema differs from the ORM in {len(flat)} place(s):"
        )
        for diff in flat:
            print(f"  - {_describe(diff)}")
        print(
            "\nEvery difference is a change the migrations do not make. Add it to a "
            "revision -- or, if a model module is new, import it in alembic/env.py "
            "and in this script first."
        )
        return 1

    tables = {t for t in sa.inspect(engine).get_table_names() if t != "alembic_version"}
    print(
        f"OK: migrations built {len(tables)} tables matching Base.metadata, "
        "with no column, index or constraint differences."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
