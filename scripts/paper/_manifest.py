"""Collect environment metadata for paper reproducibility bundles."""

from __future__ import annotations

import hashlib
import json
import os
import platform
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict


def _run(cmd: list[str], cwd: Path | None = None) -> str:
    try:
        return (
            subprocess.check_output(cmd, cwd=cwd, stderr=subprocess.DEVNULL, text=True)
            .strip()
        )
    except (subprocess.CalledProcessError, OSError):
        return "unknown"


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def collect_manifest(repo_root: Path) -> Dict[str, Any]:
    """Git hashes, script hashes, Python/platform and key package versions."""
    ver: Dict[str, Any] = {
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "python": sys.version.split()[0],
        "platform": platform.platform(),
        "cpu_count": os.cpu_count(),
        "git_commit": _run(["git", "rev-parse", "HEAD"], cwd=repo_root),
        "git_branch": _run(["git", "rev-parse", "--abbrev-ref", "HEAD"], cwd=repo_root),
    }
    try:
        from _repo_paths import BIOMARKER_ROOT

        ver["biomarker_identifier_git_commit"] = _run(
            ["git", "rev-parse", "HEAD"], cwd=BIOMARKER_ROOT
        )
    except Exception:
        ver["biomarker_identifier_git_commit"] = "unknown"
    # The paper scripts may run from a folder that is not under version control,
    # so record a hash of each one alongside the results.
    scripts_dir = Path(__file__).resolve().parent
    ver["paper_scripts_sha256"] = {
        p.name: _sha256(p) for p in sorted(scripts_dir.glob("*.py"))
    }
    for pkg in (
        "numpy",
        "pandas",
        "sklearn",
        "scipy",
        "xgboost",
        "joblib",
        "torch",
        "shap",
    ):
        try:
            mod = __import__(pkg)
            ver[f"{pkg}_version"] = getattr(mod, "__version__", "unknown")
        except ImportError:
            ver[f"{pkg}_version"] = None
    return ver


def write_manifest(path: Path, data: Dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2), encoding="utf-8")
