#!/usr/bin/env python3
"""Generate figures from paper_output JSON artifacts."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any, Dict, Optional

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

from _repo_paths import CONFERENCE_ROOT


def _latest_matching(directory: Path, pattern: str) -> Optional[Path]:
    files = sorted(directory.glob(pattern))
    return files[-1] if files else None


def plot_roc_pr(run_json: Dict[str, Any], out_dir: Path) -> None:
    curves = run_json.get("curves", {})
    fpr = curves.get("roc_fpr", [])
    tpr = curves.get("roc_tpr", [])
    if not fpr or not tpr:
        return
    fig, ax = plt.subplots(figsize=(5, 4))
    ax.plot(fpr, tpr, lw=2, label=f"ROC (AUC = {run_json['metrics']['roc_auc']:.3f})")
    ax.plot([0, 1], [0, 1], ls="--", color="gray")
    ax.set_xlabel("False positive rate")
    ax.set_ylabel("True positive rate")
    ax.set_title("ROC curve (iBiomarker paper harness)")
    ax.legend(loc="lower right")
    fig.tight_layout()
    fig.savefig(out_dir / "figure_roc.png", dpi=200)
    plt.close(fig)


def plot_federated(fed_json: Dict[str, Any], out_dir: Path) -> None:
    fa = fed_json.get("fedavg_rounds", [])
    fp = fed_json.get("fedprox_rounds", [])
    base = fed_json.get("centralized_roc_auc")
    if not fa:
        return
    fig, ax = plt.subplots(figsize=(6, 4))
    rounds = np.arange(1, len(fa) + 1)
    ax.plot(rounds, fa, label="FedAvg (simulation)", lw=2)
    if fp:
        ax.plot(rounds, fp, label="FedProx (simulation)", lw=2)
    if base is not None:
        ax.axhline(base, color="k", ls="--", label=f"Centralized ({base:.3f})")
    ax.set_xlabel("Round")
    ax.set_ylabel("Test ROC-AUC")
    ax.set_title("Federated convergence (standalone LR experiment)")
    ax.legend()
    fig.tight_layout()
    fig.savefig(out_dir / "figure_federated_convergence.png", dpi=200)
    plt.close(fig)


def plot_stability_bar(run_json: Dict[str, Any], out_dir: Path) -> None:
    stab = run_json.get("stability_jaccard", {})
    mi = stab.get("mutual_information_top50", {})
    co = stab.get("five_method_consensus_top50", {})
    labels = ["MI only", "5-method consensus"]
    means = [mi.get("mean", 0), co.get("mean", 0)]
    stds = [mi.get("std", 0), co.get("std", 0)]
    if not any(means):
        return
    fig, ax = plt.subplots(figsize=(5, 4))
    x = np.arange(len(labels))
    ax.bar(x, means, yerr=stds, capsize=4, color=["#4e79a7", "#59a14f"])
    ax.set_xticks(x)
    ax.set_xticklabels(labels)
    ax.set_ylabel("Mean pairwise Jaccard (top-50)")
    ax.set_title("Feature selection stability (paper harness)")
    ax.set_ylim(0, 1.05)
    fig.tight_layout()
    fig.savefig(out_dir / "figure_stability_jaccard.png", dpi=200)
    plt.close(fig)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument(
        "--paper-dir",
        type=Path,
        default=CONFERENCE_ROOT / "paper_output",
        help="Directory containing paper_run_*.json and federated_sim_*.json",
    )
    ap.add_argument(
        "--figures-dir",
        type=Path,
        default=CONFERENCE_ROOT / "docs" / "conference_paper" / "figures",
    )
    args = ap.parse_args()

    pdir = args.paper_dir.resolve()
    fig_dir = args.figures_dir.resolve()
    fig_dir.mkdir(parents=True, exist_ok=True)

    run_path = _latest_matching(pdir, "paper_run_*.json")
    fed_path = _latest_matching(pdir, "federated_sim_*.json")

    if run_path:
        data = json.loads(run_path.read_text(encoding="utf-8"))
        plot_roc_pr(data, fig_dir)
        plot_stability_bar(data, fig_dir)
    if fed_path:
        data = json.loads(fed_path.read_text(encoding="utf-8"))
        plot_federated(data, fig_dir)

    print(
        json.dumps(
            {
                "figures_dir": str(fig_dir),
                "used_run": str(run_path) if run_path else None,
                "used_federated": str(fed_path) if fed_path else None,
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
