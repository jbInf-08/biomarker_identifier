#!/usr/bin/env python3
"""
Held-out evaluation, baselines and statistics for the iBiomarker conference paper.

Protocol (shared steps live in paper_pipeline.py):
  * One stratified 80/20 train/test split (seed 42). The test set is scored once;
    nothing is selected, tuned or filtered using it.
  * Main model: training-only variance filter (top 5,000 genes) -> StandardScaler
    -> mutual-information top 50 -> soft-voting ensemble of logistic regression,
    random forest and XGBoost with fixed hyperparameters.
  * Baselines on the same split: every pairing of seven feature sets (five single
    selectors, their rank-sum consensus, and no supervised selection) with four
    classifiers (LR, RF, XGBoost, ensemble). A paired, class-stratified bootstrap
    of the test set gives 95% intervals for each AUC and for its difference from
    the main model; McNemar's exact test compares errors at the 0.5 threshold.
  * Cross-validation: stratified k-fold (default 5) inside the training partition
    only, with the variance filter, scaler and selectors refit in every fold.
  * Permutation test: training labels are permuted and the selection and ensemble
    steps are refit for each permutation (the variance filter and scaler use no
    labels, so they are the same); p = (1 + #{null AUC >= observed}) / (1 + n).
  * Selection stability: class-stratified 80% subsamples of the training partition,
    every step refit on each; mean pairwise Jaccard of the top-50 sets.

Writes <output-dir>/paper_run_<UTC timestamp>.json, a TSV of all configurations
with the same stem, and paper_manifest.json.

Usage (from the conference repo root):
  python scripts/paper/reproduce.py --expression <dir>/expression.tsv \\
      --labels <dir>/labels_er.tsv --output-dir paper_output
  python scripts/paper/reproduce.py --minimal --output-dir paper_output   # smoke test
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import numpy as np
import pandas as pd
from sklearn.datasets import make_classification
from sklearn.metrics import (
    average_precision_score,
    balanced_accuracy_score,
    confusion_matrix,
    f1_score,
    matthews_corrcoef,
    precision_score,
    recall_score,
    roc_curve,
)

from _repo_paths import BIOMARKER_ROOT, CONFERENCE_ROOT

_paper_scripts = str(CONFERENCE_ROOT / "scripts" / "paper")
if _paper_scripts not in sys.path:
    sys.path.insert(0, _paper_scripts)

import paper_pipeline as pp  # noqa: E402
from _manifest import collect_manifest, write_manifest  # noqa: E402

DEFAULT_TCGA_PAPER_DIR = BIOMARKER_ROOT / "data" / "paper_datasets" / "tcga_brca_primary_er"


def _to_builtin(obj: Any) -> Any:
    if isinstance(obj, dict):
        return {str(k): _to_builtin(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [_to_builtin(v) for v in obj]
    if isinstance(obj, np.ndarray):
        return [_to_builtin(v) for v in obj.tolist()]
    if isinstance(obj, (np.integer,)):
        return int(obj)
    if isinstance(obj, (np.floating,)):
        return float(obj)
    if isinstance(obj, (np.bool_,)):
        return bool(obj)
    return obj


def make_synthetic(quick: bool, minimal: bool, seed: int) -> Tuple[pd.DataFrame, pd.Series]:
    if minimal:
        n_samples, n_features, n_informative = 120, 80, 20
    else:
        n_samples = 400 if quick else 1097
        n_features = 200 if quick else 5000
        n_informative = 25 if quick else 80
    X, y = make_classification(
        n_samples=n_samples,
        n_features=n_features,
        n_informative=n_informative,
        n_redundant=20,
        n_clusters_per_class=2,
        flip_y=0.02,
        class_sep=1.2,
        random_state=seed,
    )
    genes = [f"GENE_{i:05d}" for i in range(n_features)]
    samples = [f"SAMPLE_{i:05d}" for i in range(n_samples)]
    return pd.DataFrame(X.T, index=genes, columns=samples), pd.Series(y, index=samples)


def classification_metrics(y: np.ndarray, s: np.ndarray, thr: float = 0.5) -> Dict[str, Any]:
    pred = (s >= thr).astype(int)
    cm = confusion_matrix(y, pred, labels=[0, 1])
    return {
        "roc_auc": pp.auc_from_ranks(y, s),
        "pr_auc": float(average_precision_score(y, s)),
        "pr_auc_class0_as_positive": float(average_precision_score(1 - y, 1.0 - s)),
        "f1_weighted": float(f1_score(y, pred, average="weighted")),
        "precision_weighted": float(
            precision_score(y, pred, average="weighted", zero_division=0)
        ),
        "recall_weighted": float(recall_score(y, pred, average="weighted", zero_division=0)),
        "recall_class0": float(recall_score(y, pred, pos_label=0, zero_division=0)),
        "recall_class1": float(recall_score(y, pred, pos_label=1, zero_division=0)),
        "matthews_corrcoef": float(matthews_corrcoef(y, pred)),
        "balanced_accuracy": float(balanced_accuracy_score(y, pred)),
        "confusion_matrix_rows_true_cols_pred": cm.tolist(),
        "threshold": thr,
    }


def _parallel(n_jobs: int):
    from joblib import Parallel

    return Parallel(n_jobs=n_jobs, verbose=0)


def run_experiment(
    X_raw: np.ndarray,
    y: np.ndarray,
    sample_ids: List[str],
    gene_ids: List[str],
    *,
    seed: int,
    test_size: float,
    max_genes: int,
    top_k: int,
    cv_folds: int,
    n_boot: int,
    n_perm: int,
    n_stability: int,
    stability_fraction: float,
    n_jobs: int,
    gene_symbols: Optional[Dict[str, str]] = None,
) -> Dict[str, Any]:
    from joblib import delayed

    gene_symbols = gene_symbols or {}
    if np.bincount(y, minlength=2).min() < 2:
        raise ValueError("Each class needs at least 2 samples")
    timing: Dict[str, float] = {}
    t_start = time.perf_counter()

    # ---- outer split
    tr, te = pp.split_train_test(y, test_size, seed)
    X_tr, y_tr, X_te, y_te = X_raw[tr], y[tr], X_raw[te], y[te]

    # ---- every configuration on the outer split
    outer_timing: Dict[str, float] = {}
    t0 = time.perf_counter()
    test_scores, prep, sets = pp.evaluate_all_configs(
        X_tr, y_tr, X_te, seed, max_genes=max_genes, k=top_k, n_jobs=n_jobs, timings=outer_timing
    )
    timing["outer_split_all_configs"] = time.perf_counter() - t0
    main_key = (pp.MAIN_SELECTOR, pp.MAIN_CLASSIFIER)
    s_main = test_scores[main_key]
    pred_main = (s_main >= 0.5).astype(int)

    # ---- paired bootstrap on the test set
    t0 = time.perf_counter()
    boot_idx = pp.stratified_bootstrap_indices(y_te, n_boot, np.random.default_rng([seed, 2]))
    boot_main = pp.bootstrap_aucs(y_te, s_main, boot_idx)
    auc_main = pp.auc_from_ranks(y_te, s_main)
    configs: Dict[str, Dict[str, Any]] = {}
    for (fs, clf), s in test_scores.items():
        b = pp.bootstrap_aucs(y_te, s, boot_idx)
        d = b - boot_main
        m = classification_metrics(y_te, s)
        m["roc_auc_bootstrap_median"] = float(np.median(b))
        m["roc_auc_bootstrap_ci95"] = [float(np.quantile(b, 0.025)), float(np.quantile(b, 0.975))]
        entry: Dict[str, Any] = {
            "feature_set": fs,
            "feature_set_label": pp.FEATURE_SET_LABELS[fs],
            "classifier": clf,
            "classifier_label": pp.CLASSIFIER_LABELS[clf],
            "is_main": (fs, clf) == main_key,
            "n_features": int(len(sets[fs])),
            "test": m,
        }
        if (fs, clf) != main_key:
            entry["vs_main"] = {
                "delta_roc_auc": float(m["roc_auc"] - auc_main),
                "delta_ci95": [float(np.quantile(d, 0.025)), float(np.quantile(d, 0.975))],
                "fraction_bootstrap_delta_le_0": float(np.mean(d <= 0)),
                "mcnemar_exact_main_vs_this": pp.mcnemar_exact(
                    y_te, pred_main, (s >= 0.5).astype(int)
                ),
            }
        configs[f"{fs}|{clf}"] = entry
    timing["bootstrap_and_paired_tests"] = time.perf_counter() - t0

    # ---- cross-validation inside the training partition
    t0 = time.perf_counter()
    n_folds = int(min(cv_folds, np.bincount(y_tr, minlength=2).min()))
    cv_done = n_folds >= 2
    if cv_done:
        folds = pp.stratified_folds(y_tr, n_folds, seed)
        fold_aucs = _parallel(n_jobs)(
            delayed(pp.cv_fold_task)(X_tr, y_tr, a, b, seed, max_genes, top_k)
            for a, b in folds
        )
        for key, entry in configs.items():
            vals = [fa[key] for fa in fold_aucs]
            entry["cv"] = {
                "n_folds": n_folds,
                "roc_auc_mean": float(np.mean(vals)),
                "roc_auc_sd": float(np.std(vals)),
                "folds": [float(v) for v in vals],
            }
    timing["cross_validation"] = time.perf_counter() - t0

    # ---- permutation test of the main pipeline
    t0 = time.perf_counter()
    Z_tr = prep.transform(X_tr)
    Z_te = prep.transform(X_te)
    perm_seeds = np.random.default_rng([seed, 1]).integers(0, 2**31 - 1, size=n_perm)
    null = np.asarray(
        _parallel(n_jobs)(
            delayed(pp.permutation_task)(Z_tr, y_tr, Z_te, y_te, int(ps), seed, top_k)
            for ps in perm_seeds
        ),
        dtype=float,
    )
    n_ge = int(np.sum(null >= auc_main))
    timing["permutation_test"] = time.perf_counter() - t0

    # ---- selection stability on training subsamples
    t0 = time.perf_counter()
    sub_rng = np.random.default_rng([seed, 3])
    subs = [pp.stratified_subsample(y_tr, stability_fraction, sub_rng) for _ in range(n_stability)]
    stab_sets = _parallel(n_jobs)(
        delayed(pp.stability_task)(X_tr, y_tr, sub, seed, max_genes, top_k) for sub in subs
    )
    stab_names = {
        "mi": f"mutual_information_top{top_k}",
        "f_test": f"f_test_top{top_k}",
        "chi2": f"chi2_top{top_k}",
        "rf_importance": f"rf_importance_top{top_k}",
        "l1_logreg": f"l1_logreg_top{top_k}",
        pp.CONSENSUS: f"five_method_consensus_top{top_k}",
    }
    stability: Dict[str, Any] = {}
    for m, name in stab_names.items():
        mean, sd, n_pairs = pp.pairwise_jaccard([np.asarray(s[m]) for s in stab_sets])
        stability[name] = {"mean": mean, "std": sd, "runs": n_stability, "pairs": n_pairs}
    timing["stability"] = time.perf_counter() - t0
    timing["total"] = time.perf_counter() - t_start

    # ---- main-model summary and selected genes
    m_main = configs[f"{main_key[0]}|{main_key[1]}"]["test"]
    fpr, tpr, _ = roc_curve(y_te, s_main)

    def genes_of(fs: str) -> List[Dict[str, str]]:
        cols = prep.gene_idx[sets[fs]]
        return [
            {"gene_id": gene_ids[c], "gene_name": gene_symbols.get(gene_ids[c], "")}
            for c in cols
        ]

    main_cols = set(prep.gene_idx[sets[pp.MAIN_SELECTOR]].tolist())
    overlap = {
        fs: {
            "jaccard_with_main_set": pp.jaccard(main_cols, prep.gene_idx[sets[fs]]),
            "n_shared_with_main_set": len(main_cols & set(prep.gene_idx[sets[fs]].tolist())),
        }
        for fs in pp.SELECTORS + (pp.CONSENSUS,)
    }

    cv_main = configs[f"{main_key[0]}|{main_key[1]}"].get("cv", {})
    return {
        "n_samples": int(len(y)),
        "n_features_input": int(X_raw.shape[1]),
        "n_features_after_variance_filter": int(len(prep.gene_idx)),
        "n_features_used": int(len(sets[pp.MAIN_SELECTOR])),
        "test_size": int(len(te)),
        "split": {
            "n_train": int(len(tr)),
            "n_test": int(len(te)),
            "train_class_counts": np.bincount(y_tr, minlength=2).tolist(),
            "test_class_counts": np.bincount(y_te, minlength=2).tolist(),
            "test_sample_ids": [sample_ids[i] for i in te],
        },
        "main_model": {
            "feature_set": pp.MAIN_SELECTOR,
            "classifier": pp.MAIN_CLASSIFIER,
            "selected_genes": genes_of(pp.MAIN_SELECTOR),
        },
        "consensus_selected_genes": genes_of(pp.CONSENSUS),
        "selector_overlap_with_main_set": overlap,
        "metrics": m_main,
        "curves": {"roc_fpr": fpr.tolist(), "roc_tpr": tpr.tolist()},
        "cross_validation": cv_main,
        "permutation_null": {
            "n_permutations": int(n_perm),
            "observed_roc_auc": float(auc_main),
            "n_null_auc_ge_observed": n_ge,
            "p_value": float((1 + n_ge) / (1 + n_perm)),
            "null_roc_auc_mean": float(np.mean(null)) if n_perm else float("nan"),
            "null_roc_auc_sd": float(np.std(null)) if n_perm else float("nan"),
            "null_roc_auc_max": float(np.max(null)) if n_perm else float("nan"),
            "procedure": "training labels permuted; selection and ensemble refit on each "
            "permutation; test labels unchanged; p = (1 + n_ge) / (1 + n_permutations)",
        },
        "stability_jaccard": stability,
        "configurations": configs,
        "timing_seconds": {"stages": timing, "outer_split_steps": outer_timing},
    }


def write_config_table(results: Dict[str, Any], path: Path) -> None:
    rows = []
    for key, e in results["configurations"].items():
        t = e["test"]
        vs = e.get("vs_main", {})
        cv = e.get("cv", {})
        rows.append(
            {
                "feature_set": e["feature_set"],
                "classifier": e["classifier"],
                "main": e["is_main"],
                "n_features": e["n_features"],
                "test_auc": t["roc_auc"],
                "test_auc_ci_lo": t["roc_auc_bootstrap_ci95"][0],
                "test_auc_ci_hi": t["roc_auc_bootstrap_ci95"][1],
                "delta_vs_main": vs.get("delta_roc_auc", 0.0),
                "delta_ci_lo": vs.get("delta_ci95", [0.0, 0.0])[0],
                "delta_ci_hi": vs.get("delta_ci95", [0.0, 0.0])[1],
                "mcnemar_p": vs.get("mcnemar_exact_main_vs_this", {}).get("p_value", 1.0),
                "pr_auc": t["pr_auc"],
                "mcc": t["matthews_corrcoef"],
                "balanced_accuracy": t["balanced_accuracy"],
                "recall_class0": t["recall_class0"],
                "recall_class1": t["recall_class1"],
                "cv_auc_mean": cv.get("roc_auc_mean", float("nan")),
                "cv_auc_sd": cv.get("roc_auc_sd", float("nan")),
            }
        )
    pd.DataFrame(rows).to_csv(path, sep="\t", index=False, float_format="%.4f")


def main() -> None:
    ap = argparse.ArgumentParser(description="iBiomarker paper evaluation bundle")
    ap.add_argument("--output-dir", type=Path, default=CONFERENCE_ROOT / "paper_output")
    ap.add_argument("--expression", type=Path, default=None, help="Genes x samples TSV")
    ap.add_argument("--labels", type=Path, default=None, help="Samples x label TSV (column 1)")
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--test-size", type=float, default=pp.TEST_SIZE)
    ap.add_argument("--max-genes", type=int, default=pp.MAX_VARIANCE_GENES,
                    help="Training-only variance filter size (0 = keep all genes)")
    ap.add_argument("--top-k", type=int, default=pp.TOP_K)
    ap.add_argument("--cv-folds", type=int, default=5)
    ap.add_argument("--n-boot", type=int, default=None, help="Default 1000 (quick 200, minimal 20)")
    ap.add_argument("--n-perm", type=int, default=None, help="Default 500 (quick 24, minimal 5)")
    ap.add_argument("--n-stability", type=int, default=None, help="Default 20 (quick 4, minimal 2)")
    ap.add_argument("--stability-fraction", type=float, default=0.8)
    ap.add_argument("--n-jobs", type=int, default=-1,
                    help="Parallel workers for folds, permutations and subsamples")
    ap.add_argument("--quick", action="store_true", help="Fewer bootstrap/permutation draws")
    ap.add_argument("--minimal", action="store_true", help="Tiny synthetic data (smoke test)")
    args = ap.parse_args()
    if args.minimal:
        args.quick = True
    n_boot = args.n_boot or (20 if args.minimal else 200 if args.quick else 1000)
    n_perm = args.n_perm if args.n_perm is not None else (5 if args.minimal else 24 if args.quick else 500)
    n_stab = args.n_stability or (2 if args.minimal else 4 if args.quick else 20)

    if args.expression is None and args.labels is None and not args.minimal:
        ex = DEFAULT_TCGA_PAPER_DIR / "expression.tsv"
        lb = DEFAULT_TCGA_PAPER_DIR / "labels_er.tsv"
        if ex.is_file() and lb.is_file():
            args.expression, args.labels = ex, lb

    out = args.output_dir.resolve()
    out.mkdir(parents=True, exist_ok=True)

    data_info: Dict[str, Any]
    if args.expression and args.labels:
        X_raw, y, samples, genes = pp.load_dataset(args.expression, args.labels)
        symbols = pp.load_gene_symbols(args.expression)
        meta_path = args.expression.with_name("dataset_meta.json")
        data_info = {
            "source": "files",
            "expression": str(args.expression),
            "labels": str(args.labels),
            "expression_sha256": pp.sha256_file(args.expression),
            "labels_sha256": pp.sha256_file(args.labels),
            "dataset_meta": json.loads(meta_path.read_text(encoding="utf-8"))
            if meta_path.is_file()
            else None,
        }
    else:
        expr, lab = make_synthetic(args.quick, args.minimal, args.seed)
        X_raw, y, samples, genes = pp.align_expression_labels(expr, lab)
        symbols = {}
        data_info = {"source": "synthetic make_classification", "minimal": args.minimal}
    data_info.update(
        {
            "n_samples": int(len(y)),
            "n_genes": int(X_raw.shape[1]),
            "class_counts": np.bincount(y, minlength=2).tolist(),
            "n_missing_values": int(np.isnan(X_raw).sum()),
        }
    )

    manifest = collect_manifest(CONFERENCE_ROOT)
    settings = {
        "seed": args.seed,
        "test_size": args.test_size,
        "max_genes": args.max_genes,
        "top_k": args.top_k,
        "cv_folds": args.cv_folds,
        "n_boot": n_boot,
        "n_perm": n_perm,
        "n_stability": n_stab,
        "stability_fraction": args.stability_fraction,
        "n_jobs": args.n_jobs,
        "quick": args.quick,
        "minimal": args.minimal,
        "command": " ".join(sys.argv),
    }
    manifest["reproduce"] = settings
    write_manifest(out / "paper_manifest.json", manifest)

    results = run_experiment(
        X_raw,
        y,
        samples,
        genes,
        seed=args.seed,
        test_size=args.test_size,
        max_genes=args.max_genes,
        top_k=args.top_k,
        cv_folds=args.cv_folds,
        n_boot=n_boot,
        n_perm=n_perm,
        n_stability=n_stab,
        stability_fraction=args.stability_fraction,
        n_jobs=args.n_jobs,
        gene_symbols=symbols,
    )
    results = {
        "protocol": {
            "split": f"stratified holdout, test_size={args.test_size}, seed={args.seed}",
            "order": [
                "train/test split",
                "training-median imputation of missing values (none expected)",
                f"training-only variance filter (top {args.max_genes} genes)",
                "StandardScaler fit on training rows",
                f"supervised selection on training rows (top {args.top_k})",
                "classifier with fixed hyperparameters",
            ],
            "main_model": {"feature_set": pp.MAIN_SELECTOR, "classifier": pp.MAIN_CLASSIFIER},
            "hyperparameters": "fixed, not tuned on these data",
            "classifier_params": pp.CLASSIFIER_PARAMS,
            "selector_params": pp.SELECTOR_PARAMS,
            "decision_threshold": 0.5,
            "cross_validation": "stratified k-fold inside the training partition; "
            "variance filter, scaler and selection refit per fold",
            "bootstrap": f"{n_boot} class-stratified resamples of the test set, shared "
            "by all configurations (paired); percentile intervals",
            "permutation": f"{n_perm} permutations of the training labels; selection "
            "and ensemble refit; p = (1 + n_ge) / (1 + n)",
            "stability": f"{n_stab} class-stratified {args.stability_fraction:.0%} "
            "subsamples of the training partition; all steps refit; mean pairwise Jaccard",
            "settings": settings,
        },
        "data": data_info,
        **results,
        "manifest": manifest,
        "cpu_count": os.cpu_count(),
    }
    results = _to_builtin(results)

    ts = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    path = out / f"paper_run_{ts}.json"
    path.write_text(json.dumps(results, indent=2), encoding="utf-8")
    write_config_table(results, out / f"paper_run_{ts}_configs.tsv")
    pn = results["permutation_null"]
    print(
        json.dumps(
            {
                "wrote": str(path),
                "roc_auc": results["metrics"]["roc_auc"],
                "roc_auc_ci95": results["metrics"]["roc_auc_bootstrap_ci95"],
                "cv_auc_mean": results["cross_validation"].get("roc_auc_mean"),
                "permutation_p": pn["p_value"],
                "total_seconds": results["timing_seconds"]["stages"]["total"],
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
