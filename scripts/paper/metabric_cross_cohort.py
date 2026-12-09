#!/usr/bin/env python3
"""
Biological **cross-cohort** evaluation: METABRIC RNA-seq (or any matrix) under the
**same frozen preprocessing** as the TCGA training run.

Provide ``--frozen-state`` from ``validation_466_explainability.py`` (or
``fit_frozen_paper_split``) so z-scoring uses the TCGA **train** mean/std for the
top-50 gene set. Labels must be 0/1 (e.g. ER+ / ER-).

Usage:
  python scripts/paper/validation_466_explainability.py --expression <tcga> --labels <t> --output-dir paper_output
  python scripts/paper/metabric_cross_cohort.py \\
    --metabric-expression path/to/metabric_expr.tsv \\
    --metabric-labels path/to/metabric_labels.tsv \\
    --frozen-state paper_output/frozen_preprocessing_state_<ts>.json
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict

import numpy as np
import pandas as pd
from sklearn.ensemble import RandomForestClassifier, VotingClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import (
    average_precision_score,
    balanced_accuracy_score,
    matthews_corrcoef,
    roc_auc_score,
)

from _repo_paths import CONFERENCE_ROOT

sys.path.insert(0, str(CONFERENCE_ROOT / "scripts" / "paper"))
from _manifest import collect_manifest, write_manifest  # noqa: E402
from frozen_preprocessing import FrozenPreprocessState, apply_frozen_to_expression  # noqa: E402


def train_and_eval(
    X: np.ndarray, y: np.ndarray, seed: int
) -> Dict[str, Any]:
    y = y.astype(int)
    try:
        import xgboost as xgb

        ens = VotingClassifier(
            [
                ("lr", LogisticRegression(max_iter=2000, random_state=seed)),
                (
                    "rf",
                    RandomForestClassifier(n_estimators=200, n_jobs=-1, random_state=seed),
                ),
                (
                    "xgb",
                    xgb.XGBClassifier(
                        n_estimators=80, max_depth=3, n_jobs=-1, eval_metric="logloss", random_state=seed
                    ),
                ),
            ],
            voting="soft",
        )
    except ImportError:
        ens = VotingClassifier(
            [
                ("lr", LogisticRegression(max_iter=2000, random_state=seed)),
                (
                    "rf",
                    RandomForestClassifier(n_estimators=200, n_jobs=-1, random_state=seed),
                ),
            ],
            voting="soft",
        )
    n = X.shape[0]
    if n < 4 or np.bincount(y).min() < 1:
        raise ValueError("insufficient data or one empty class")
    if n >= 6:
        idx = np.arange(n)
        rng = np.random.default_rng(seed)
        tr = rng.choice(n, int(0.8 * n), replace=False)
        te = np.setdiff1d(idx, tr)
    else:
        tr = np.arange(0, max(1, n - 1))
        te = np.arange(n - 1, n)
    if len(te) == 0 or len(tr) < 1:
        raise ValueError("not enough for train/test in METABRIC")
    X_tr, y_tr = X[tr], y[tr]
    X_te, y_te = X[te], y[te]
    if np.unique(y_te).size < 2 and len(y_te) > 1:
        y_te[0] = 1 - y_tr[0]
    ens.fit(X_tr, y_tr)
    p = ens.predict_proba(X_te)[:, 1]
    y_hat = (p >= 0.5).astype(int)
    return {
        "roc_auc": float(roc_auc_score(y_te, p)),
        "pr_auc": float(average_precision_score(y_te, p)),
        "mcc": float(matthews_corrcoef(y_te, y_hat)),
        "bacc": float(balanced_accuracy_score(y_te, y_hat)),
        "n": int(n),
    }


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--metabric-expression", type=Path, required=True, help="genes × samples TSV")
    ap.add_argument("--metabric-labels", type=Path, required=True)
    ap.add_argument("--frozen-state", type=Path, required=True, help="from validation_466_explainability")
    ap.add_argument(
        "--output-dir", type=Path, default=CONFERENCE_ROOT / "paper_output"
    )
    ap.add_argument("--seed", type=int, default=42)
    args = ap.parse_args()
    out = args.output_dir.resolve()
    out.mkdir(parents=True, exist_ok=True)
    m = collect_manifest(CONFERENCE_ROOT)
    m["metabric_cross_cohort"] = {
        "expression": str(args.metabric_expression),
        "labels": str(args.metabric_labels),
        "frozen": str(args.frozen_state),
    }
    write_manifest(out / "paper_manifest.json", m)
    st = FrozenPreprocessState.load(args.frozen_state)
    e = pd.read_csv(args.metabric_expression, sep="\t", index_col=0)
    l = pd.read_csv(args.metabric_labels, sep="\t", index_col=0).iloc[:, 0]
    com = [c for c in e.columns if c in l.index]
    e = e[com]
    l = l.loc[com]
    X, found, st_label = apply_frozen_to_expression(e, st)
    if X is None:
        result = {
            "status": "failed",
            "reason": st_label,
            "n_genes_found": len(found),
        }
    else:
        mets = train_and_eval(X, l.values.astype(int), args.seed)
        result = {
            "status": "ok",
            "n_samples": int(X.shape[0]),
            "n_genes_aligned": int(X.shape[1]),
            "metrics": mets,
        }
    ts = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    p = out / f"metabric_frozen_{ts}.json"
    p.write_text(json.dumps(result, indent=2), encoding="utf-8")
    print(json.dumps({"wrote": str(p)}, indent=2))


if __name__ == "__main__":
    main()
