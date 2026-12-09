"""Conference repo (this tree) vs. the iBiomarker application repo (biomarker_identifier)."""

from __future__ import annotations

import os
from pathlib import Path

# conference/ (parent of scripts/)
CONFERENCE_ROOT = Path(__file__).resolve().parents[2]


def biomarker_root() -> Path:
    override = (os.environ.get("BIOMARKER_IDENTIFIER_ROOT") or "").strip()
    if override:
        return Path(override)
    return CONFERENCE_ROOT.parent / "biomarker_identifier"


BIOMARKER_ROOT = biomarker_root()
