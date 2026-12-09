#!/usr/bin/env python3
"""
Software check on a second public data set (NOT a biological replication of the ER model).

Runs the paper's pipeline code (paper_pipeline.fit_pipeline: split first, scaler and
mutual-information selection fit on training rows, soft-voting ensemble) on scikit-learn's
Wisconsin breast cancer data (569 samples, 30 features, benign vs malignant). This shows the
code runs end to end on an unrelated tabular data set; the features have nothing to do with
TCGA-BRCA expression, so it is not external validation of the ER classifier.

A real external cohort (e.g. METABRIC with ER labels) can be passed with --expression and
--labels in the reproduce.py layout (genes x samples TSV, samples x label TSV); platform
differences such as microarray vs RNA-seq must then be handled and reported.

Usage:
  python scripts/paper/external_validation.py --output-dir paper_output
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
from sklearn.datasets import load_breast_cancer
from sklearn.metrics import average_precision_score, balanced_accuracy_score, matthews_corrcoef

from _repo_paths import CONFERENCE_ROOT

sys.path.insert(0, str(CONFERENCE_ROOT / "scripts" / "paper"))
import paper_pipeline as pp  # noqa: E402
from _manifest import collect_manifest, write_manifest  # noqa: E402


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--output-dir", type=Path, default=CONFERENCE_ROOT / "paper_output")
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--top-k", type=int, default=15)
    ap.add_argument("--expression", type=Path, default=None,
                    help="Optional genes x samples matrix (reproduce.py layout)")
    ap.add_argument("--labels", type=Path, default=None, help="Optional samples x label TSV")
    args = ap.parse_args()
    out = args.output_dir.resolve()
    out.mkdir(parents=True, exist_ok=True)

    if args.expression is not None and args.labels is not None:
        X, y, _, _ = pp.load_dataset(args.expression, args.labels)
        dataset = "custom_tsv"
        max_genes = pp.MAX_VARIANCE_GENES
    else:
        bunch = load_breast_cancer()
        X, y = bunch.data.astype(np.float64), bunch.target.astype(int)
        dataset = "sklearn.datasets.load_breast_cancer"
        max_genes = 0  # 30 features: no variance filter
    manifest = collect_manifest(CONFERENCE_ROOT)
    manifest["external_validation"] = {"dataset": dataset, "seed": args.seed,
                                       "command": " ".join(sys.argv)}
    write_manifest(out / "paper_manifest.json", manifest)

    tr, te = pp.split_train_test(y, pp.TEST_SIZE, args.seed)
    k = min(args.top_k, X.shape[1])
    fit = pp.fit_pipeline(
        X[tr], y[tr], args.seed, selector=pp.MAIN_SELECTOR, classifier=pp.MAIN_CLASSIFIER,
        max_genes=max_genes, k=k, n_jobs=-1,
    )
    p = fit.predict_proba(X[te])
    y_te = y[te]
    y_hat = (p >= 0.5).astype(int)
    result = {
        "dataset": dataset,
        "task_note": "Software check only; not a biological replication of the TCGA ER model.",
        "n_samples": int(len(y)),
        "n_features": int(X.shape[1]),
        "n_test": int(len(te)),
        "top_k": int(k),
        "metrics": {
            "roc_auc": pp.auc_from_ranks(y_te, p),
            "pr_auc": float(average_precision_score(y_te, p)),
            "matthews_corrcoef": float(matthews_corrcoef(y_te, y_hat)),
            "balanced_accuracy": float(balanced_accuracy_score(y_te, y_hat)),
        },
        "manifest": manifest,
    }
    ts = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    path = out / f"external_validation_{ts}.json"
    path.write_text(json.dumps(result, indent=2), encoding="utf-8")
    print(json.dumps({"wrote": str(path), **result["metrics"]}, indent=2))


if __name__ == "__main__":
    main()
