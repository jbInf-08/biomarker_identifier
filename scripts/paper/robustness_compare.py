#!/usr/bin/env python3
"""
Side-by-side comparison: ``run_complete_pipeline`` (standard) vs stratified holdout
with optional graph augmentation and shallow GCN — one JSON for the paper / ops.

Uses the same data loader as ``reproduce.py`` (TCGA TSVs if present, else synthetic).

Usage (from repo root):
  python scripts/paper/robustness_compare.py --output-dir paper_output --quick
  python scripts/paper/robustness_compare.py --expression data/.../expression.tsv --labels data/.../labels_er.tsv
  # Real cohorts with ~5k genes: add --max-genes and often --quick so the run finishes in sane time.
  python scripts/paper/robustness_compare.py --expression .../expression.tsv --labels .../labels_er.tsv --quick --max-genes 2000
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Tuple

import numpy as np
import pandas as pd

from _repo_paths import BIOMARKER_ROOT, CONFERENCE_ROOT

_BACKEND = BIOMARKER_ROOT / "backend"
if str(_BACKEND) not in sys.path:
    sys.path.insert(0, str(_BACKEND))
sys.path.insert(0, str(CONFERENCE_ROOT / "scripts" / "paper"))

from _manifest import collect_manifest, write_manifest  # noqa: E402

from app.ml_models.graph_augmented import adjacency_from_named_edges  # noqa: E402
from app.ml_models.ml_pipeline import MLPipeline  # noqa: E402


def _chain_edges(genes: List[str]) -> List[Tuple[str, str, float]]:
    """Toy PPI chain for demos when no real STRING edges are provided."""
    edges = []
    for i in range(len(genes) - 1):
        edges.append((genes[i], genes[i + 1], 0.85))
    return edges


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--output-dir", type=Path, default=CONFERENCE_ROOT / "paper_output")
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--quick", action="store_true", help="Small bootstrap counts")
    ap.add_argument("--minimal", action="store_true", help="CI smoke (implies --quick)")
    ap.add_argument("--expression", type=Path, default=None)
    ap.add_argument("--labels", type=Path, default=None)
    ap.add_argument(
        "--max-genes",
        type=int,
        default=None,
        metavar="N",
        help="Keep only top-N genes by cross-sample variance (deterministic). Omit for all genes.",
    )
    args = ap.parse_args()
    if args.minimal:
        args.quick = True

    from reproduce import load_or_make_data  # noqa: E402

    expr, lab = load_or_make_data(
        args.expression, args.labels, args.quick, args.seed, args.minimal
    )
    n_genes_before_subsample = int(expr.shape[0])
    if args.max_genes is not None and expr.shape[0] > args.max_genes:
        var = expr.var(axis=1)
        top = var.nlargest(args.max_genes).index
        expr = expr.loc[top]

    X = expr.T
    y = lab.astype(int)

    n_boot = 1 if args.minimal else (24 if args.quick else 50)
    n_feat = 8 if args.minimal else (25 if args.quick else 40)
    cv_folds = 2 if args.minimal else 3
    n_perm = 0 if args.quick else (5 if args.minimal else 24)
    # Full consensus (5 methods × many bootstraps) + hyperopt on wide TCGA matrices can take hours.
    consensus_fast = (["random_forest", "f_test"] if (args.quick or args.minimal) else None)

    genes = list(X.columns)
    A_full = adjacency_from_named_edges(genes, _chain_edges(genes))

    pipe = MLPipeline(random_state=args.seed, n_jobs=-1)

    gene_subsample: Dict[str, Any] | None = None
    if args.max_genes is not None and n_genes_before_subsample > args.max_genes:
        gene_subsample = {
            "method": "top_variance",
            "max_genes": args.max_genes,
            "n_genes_before_subsample": n_genes_before_subsample,
        }

    out: Dict[str, Any] = {
        "manifest_note": "robustness_compare bundles standard pipeline vs holdout tracks",
        "data": {
            "n_samples": int(len(y)),
            "n_genes": int(X.shape[1]),
            "gene_subsample": gene_subsample,
        },
        "standard": {},
        "holdout_plain": {},
        "holdout_graph_augment": {},
        "holdout_graph_gcn": {},
    }

    out["standard"] = pipe.run_complete_pipeline(
        X,
        y,
        n_features=n_feat,
        use_consensus_selection=not args.minimal,
        n_bootstrap=n_boot,
        cv_folds=cv_folds,
        n_permutations=n_perm,
        run_shap_analysis=False,
        consensus_methods=consensus_fast,
        optimize_hyperparameters=not (args.minimal or args.quick),
        run_nested_cross_validation=not (args.minimal or args.quick),
        leak_safe_mode=False,
    )

    pipe2 = MLPipeline(random_state=args.seed, n_jobs=-1)
    out["holdout_plain"] = pipe2.run_stratified_holdout_evaluation(
        X,
        y,
        test_size=0.25,
        n_features=n_feat,
        n_bootstrap=n_boot,
        graph_adjacency=None,
        graph_adjacency_pre_selection=None,
        graph_augment_mode=None,
        train_shallow_gcn=False,
        optimize_hyperparameters=False,
        cv_folds=cv_folds,
        consensus_methods=consensus_fast,
    )

    pipe3 = MLPipeline(random_state=args.seed, n_jobs=-1)
    out["holdout_graph_augment"] = pipe3.run_stratified_holdout_evaluation(
        X,
        y,
        test_size=0.25,
        n_features=n_feat,
        n_bootstrap=n_boot,
        graph_adjacency_pre_selection=A_full,
        graph_augment_mode="concat",
        train_shallow_gcn=False,
        optimize_hyperparameters=False,
        cv_folds=cv_folds,
        consensus_methods=consensus_fast,
    )

    if args.minimal:
        out["holdout_graph_gcn"] = {
            "skipped": True,
            "reason": "minimal smoke mode skips shallow GCN for CI speed",
        }
    else:
        try:
            import torch  # noqa: F401

            pipe4 = MLPipeline(random_state=args.seed, n_jobs=-1)
            out["holdout_graph_gcn"] = pipe4.run_stratified_holdout_evaluation(
                X,
                y,
                test_size=0.25,
                n_features=n_feat,
                n_bootstrap=n_boot,
                graph_adjacency_pre_selection=A_full,
                graph_augment_mode=None,
                train_shallow_gcn=True,
                optimize_hyperparameters=False,
                cv_folds=cv_folds,
                consensus_methods=consensus_fast,
            )
        except Exception as e:
            out["holdout_graph_gcn"] = {"skipped": True, "reason": str(e)}

    out_dir = args.output_dir.resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    manifest = collect_manifest(CONFERENCE_ROOT)
    manifest["robustness_compare"] = {
        "seed": args.seed,
        "quick": args.quick,
        "minimal": args.minimal,
        "max_genes": args.max_genes,
    }
    write_manifest(out_dir / "paper_manifest.json", manifest)

    ts = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    path = out_dir / f"robustness_compare_{ts}.json"

    def _strip(obj: Any) -> Any:
        if isinstance(obj, dict):
            skip = {"model", "trained_models_", "best_model_", "net_"}
            return {
                k: _strip(v)
                for k, v in obj.items()
                if k not in skip and k != "raw_results"
            }
        if isinstance(obj, list):
            return [_strip(v) for v in obj]
        if isinstance(obj, (np.floating, np.integer)):
            return float(obj) if isinstance(obj, np.floating) else int(obj)
        if isinstance(obj, np.ndarray):
            return obj.tolist()
        if hasattr(obj, "tolist"):
            try:
                return obj.tolist()
            except Exception:
                return str(type(obj).__name__)
        return obj

    path.write_text(json.dumps(_strip(out), indent=2, default=str), encoding="utf-8")
    print(json.dumps({"wrote": str(path)}, indent=2))


if __name__ == "__main__":
    main()
