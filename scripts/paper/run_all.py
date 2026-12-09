#!/usr/bin/env python3
"""Run full paper artifact pipeline: reproduce → federated_sim → external_validation → figures."""

from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path

from _repo_paths import CONFERENCE_ROOT


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--output-dir", type=Path, default=CONFERENCE_ROOT / "paper_output")
    ap.add_argument("--quick", action="store_true")
    ap.add_argument(
        "--minimal",
        action="store_true",
        help="Forward --minimal to reproduce and federated_sim (CI)",
    )
    ap.add_argument("--seed", type=int, default=42)
    args = ap.parse_args()

    py = sys.executable
    base = [py, str(CONFERENCE_ROOT / "scripts" / "paper" / "reproduce.py")]
    cmd_rep = base + ["--output-dir", str(args.output_dir), "--seed", str(args.seed)]
    if args.minimal:
        cmd_rep.append("--minimal")
    elif args.quick:
        cmd_rep.append("--quick")

    fed_extra = []
    if args.minimal:
        fed_extra.append("--minimal")
    elif args.quick:
        fed_extra.append("--quick")

    steps = [
        cmd_rep,
        [
            py,
            str(CONFERENCE_ROOT / "scripts" / "paper" / "federated_sim.py"),
            "--output-dir",
            str(args.output_dir),
            "--seed",
            str(args.seed),
        ]
        + fed_extra,
        [
            py,
            str(CONFERENCE_ROOT / "scripts" / "paper" / "external_validation.py"),
            "--output-dir",
            str(args.output_dir),
            "--seed",
            str(args.seed),
        ],
        [
            py,
            str(CONFERENCE_ROOT / "scripts" / "paper" / "figures.py"),
            "--paper-dir",
            str(args.output_dir),
        ],
    ]

    for cmd in steps:
        print("Running:", " ".join(cmd), flush=True)
        subprocess.check_call(cmd, cwd=str(CONFERENCE_ROOT))


if __name__ == "__main__":
    main()
