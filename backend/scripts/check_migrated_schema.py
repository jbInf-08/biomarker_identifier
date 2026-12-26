#!/usr/bin/env python
"""Assert that the migrated database matches the ORM.

Run this straight after ``alembic upgrade head``. It is the check that the
migration history had been missing: the baseline revision created no tables at
all, every later revision declared foreign keys against tables nothing created,
and CI papered over the resulting failure with a ``create_all`` fallback -- so
the test suite ran against a schema the migrations had never built, and the
divergence stayed invisible.

Exits non-zero, naming the tables, when the two disagree.
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import sqlalchemy as sa  # noqa: E402

from app.core.database import Base, engine  # noqa: E402

# Importing these for the side effect on Base.metadata; app.models.__init__
# imports only three of them, which is how the schema came to be incomplete.
from app.models import (  # noqa: E402,F401
    biomarker_model,
    data_model,
    federated,
    platform_models,
    run_model,
    tenant_model,
    user_model,
)


def main() -> int:
    built = {t for t in sa.inspect(engine).get_table_names() if t != "alembic_version"}
    expected = set(Base.metadata.tables)

    missing = sorted(expected - built)
    unexpected = sorted(built - expected)

    if missing:
        print(
            f"ERROR: the ORM maps {len(missing)} table(s) "
            "the migrations did not build:"
        )
        for name in missing:
            print(f"  - {name}")
    if unexpected:
        print(
            f"ERROR: the database holds {len(unexpected)} table(s) "
            "the ORM does not map:"
        )
        for name in unexpected:
            print(f"  - {name}")
    if missing or unexpected:
        print(
            "\nIf a model module was added, import it in alembic/env.py and in this "
            "script, then generate a revision for it."
        )
        return 1

    print(f"OK: migrations built {len(built)} tables, matching Base.metadata exactly.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
