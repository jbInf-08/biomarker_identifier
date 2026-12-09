#!/usr/bin/env python3
"""
SHAP attributions and pathway over-representation for the paper's main model.

The model is rebuilt with exactly the split, preprocessing, feature selection and
ensemble that reproduce.py evaluates (paper_pipeline.fit_pipeline with the main
selector and classifier), so its held-out AUC must equal the "roc_auc" reported by
reproduce.py on the same data and seed; the JSON records it for that check.

Attributions are computed on the held-out samples. Gene symbols come from genes.tsv
next to the expression file (GENCODE names written by fetch_tcga_brca_er.py) and fall
back to mygene. Over-representation analysis (Enrichr through gseapy) uses all
selected genes against Enrichr's own background, so it is exploratory.

The file name is kept from the earlier 466-sample cohort.

Usage (from the conference repo root):
  python scripts/paper/validation_466_explainability.py --output-dir paper_output \\
    --expression <dir>/expression.tsv --labels <dir>/labels_er.tsv --explainer tree
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

import numpy as np

from _repo_paths import CONFERENCE_ROOT

sys.path.insert(0, str(CONFERENCE_ROOT / "scripts" / "paper"))
import paper_pipeline as pp  # noqa: E402
from _manifest import collect_manifest, write_manifest  # noqa: E402
from frozen_preprocessing import state_from_pipeline  # noqa: E402

ENSG = re.compile(r"^ENSG\d+(\.\d+)?(_PAR_Y)?$", re.IGNORECASE)


def map_ensembl_to_hgnc(ids: List[str]) -> Dict[str, str]:
    """Map Ensembl gene ids to HGNC symbols with mygene (network); ids on failure."""
    need: List[str] = []
    out: Dict[str, str] = {}
    for g in ids:
        if ENSG.match(str(g)):
            need.append(str(g).split(".")[0])
        else:
            out[str(g)] = str(g)
    if not need:
        return out
    try:
        import mygene

        res = mygene.MyGeneInfo().querymany(
            need, scopes="ensembl.gene", fields="symbol", species="human", as_dataframe=False
        )
    except Exception:
        res = []
    base_map: Dict[str, str] = {}
    for r in res if isinstance(res, list) else []:
        if isinstance(r, dict) and "query" in r and not r.get("notfound"):
            base_map[str(r["query"])] = str(r.get("symbol") or r["query"])
    for g in ids:
        b = str(g).split(".")[0]
        out.setdefault(str(g), base_map.get(b, b))
    return out


def gene_symbols(expression: Path, ids: List[str]) -> Dict[str, str]:
    sym = {g: s for g, s in pp.load_gene_symbols(expression).items() if s}
    missing = [g for g in ids if g not in sym]
    if missing:
        sym.update(map_ensembl_to_hgnc(missing))
    return sym


def shap_values(model, X_tr: np.ndarray, X_va: np.ndarray, explainer: str):
    import shap

    if explainer == "tree":
        rf = model.named_estimators_["rf"]
        sv = shap.TreeExplainer(rf).shap_values(X_va)
        if isinstance(sv, list):  # shap < 0.45 returns one array per class
            vals = np.asarray(sv[1])
        else:
            arr = np.asarray(sv)
            vals = arr[:, :, 1] if arr.ndim == 3 else arr
        detail = "TreeExplainer on the random-forest member of the soft-voting ensemble"
    else:
        n_bg = min(200, X_tr.shape[0])
        bg = X_tr[np.random.default_rng(42).choice(X_tr.shape[0], n_bg, replace=False)]
        sv = shap.Explainer(model.predict_proba, bg)(X_va)
        arr = np.asarray(sv.values)
        vals = arr[:, :, 1] if arr.ndim == 3 else arr
        detail = "shap.Explainer over the soft-voting ensemble predict_proba"
    return vals, detail


def enrichr_ora(symbols: List[str]) -> Dict[str, Any]:
    table: Dict[str, Any] = {
        "enriched": None,
        "note": None,
        "gene_list": f"all {len(symbols)} selected genes",
        "background": "Enrichr default (genes in the library)",
    }
    try:
        import gseapy as gp
    except ImportError:
        table["note"] = "gseapy not installed; skipped ORA"
        return table
    for lib in ("KEGG_2019_Human", "MSigDB_Hallmark_2020", "GO_Biological_Process_2021"):
        try:
            enr = gp.enrichr(
                gene_list=symbols, gene_sets=lib, organism="human", no_plot=True, outdir=None
            )
        except TypeError:
            enr = gp.enrichr(gene_list=symbols, gene_sets=lib, organism="human", outdir=None)
        except Exception as e:  # offline or Enrichr unavailable
            table["note"] = f"Enrichr request failed ({type(e).__name__}); rerun with network access"
            return table
        df = getattr(enr, "res2d", None)
        if df is not None and len(df) > 0:
            table["enriched"] = df.head(20).to_dict(orient="records")
            table["library"] = lib
            return table
    table["note"] = "Enrichr returned no results"
    return table


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--expression", type=Path, required=True, help="Genes x samples (TSV)")
    ap.add_argument("--labels", type=Path, required=True, help="Samples x label (TSV, col 1)")
    ap.add_argument("--output-dir", type=Path, default=CONFERENCE_ROOT / "paper_output")
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--test-size", type=float, default=pp.TEST_SIZE)
    ap.add_argument("--validation-n", type=int, default=None,
                    help="Hold out this many samples instead of --test-size")
    ap.add_argument("--max-genes", type=int, default=pp.MAX_VARIANCE_GENES)
    ap.add_argument("--top-k", type=int, default=pp.TOP_K)
    ap.add_argument("--n-jobs", type=int, default=-1)
    ap.add_argument(
        "--explainer",
        choices=("ensemble", "tree"),
        default="ensemble",
        help="ensemble: model-agnostic SHAP over the soft-voting ensemble; "
        "tree: exact TreeSHAP on the ensemble's random-forest member",
    )
    args = ap.parse_args()
    out = args.output_dir.resolve()
    out.mkdir(parents=True, exist_ok=True)
    manifest = collect_manifest(CONFERENCE_ROOT)
    manifest["validation_466"] = {
        "expression": str(args.expression),
        "labels": str(args.labels),
        "test_size": args.validation_n or args.test_size,
        "explainer": args.explainer,
        "command": " ".join(sys.argv),
    }
    write_manifest(out / "paper_manifest.json", manifest)

    X, y, samples, genes = pp.load_dataset(args.expression, args.labels)
    tr, va = pp.split_train_test(y, args.validation_n or args.test_size, args.seed)
    fit = pp.fit_pipeline(
        X[tr], y[tr], args.seed, selector=pp.MAIN_SELECTOR, classifier=pp.MAIN_CLASSIFIER,
        max_genes=args.max_genes, k=args.top_k, n_jobs=args.n_jobs,
    )
    X_tr, X_va = fit.transform(X[tr]), fit.transform(X[va])
    y_va = y[va]
    p_va = fit.model.predict_proba(X_va)[:, 1]
    names = [genes[c] for c in fit.selected_input_columns]
    sym = gene_symbols(args.expression, names)

    vals, detail = shap_values(fit.model, X_tr, X_va, args.explainer)
    mean_abs = np.mean(np.abs(vals), axis=0)
    order = np.argsort(-mean_abs, kind="stable")
    top_rows = [
        {
            "rank": int(i + 1),
            "feature_ensembl_or_id": names[j],
            "hgnc_symbol": sym.get(names[j], names[j]),
            "mean_abs_shap": float(mean_abs[j]),
        }
        for i, j in enumerate(order[:20])
    ]
    waterfall = {
        "sample_index": 0,
        "per_feature": [
            {
                "feature_ensembl_or_id": names[j],
                "hgnc_symbol": sym.get(names[j], names[j]),
                "shap": float(vals[0, j]),
            }
            for j in order[:15]
        ],
    }
    selected_symbols = [sym.get(n, n) for n in names]
    payload = {
        "explainer": args.explainer,
        "explainer_detail": detail,
        "val_roc_auc_ensemble": pp.auc_from_ranks(y_va, p_va),
        "val_accuracy_ensemble": float(np.mean((p_va >= 0.5).astype(int) == y_va)),
        "summary_top_features": top_rows,
        "waterfall_sample0": waterfall,
        "n_val_samples": int(len(va)),
        "pathway_ora": enrichr_ora(selected_symbols),
    }
    disp = set(selected_symbols)
    result: Dict[str, Any] = {
        "n_validation_cohort": int(len(va)),
        "n_train_cohort": int(len(tr)),
        "split": {"test_size": args.validation_n or args.test_size, "seed": args.seed},
        "main_model": {"feature_set": pp.MAIN_SELECTOR, "classifier": pp.MAIN_CLASSIFIER},
        "selected_genes": [
            {"gene_id": n, "gene_name": s} for n, s in zip(names, selected_symbols)
        ],
        "biomarker_claims_hgnc_check": {
            "ESR1": "ESR1" in disp,
            "GATA3": "GATA3" in disp,
            "FOXA1": "FOXA1" in disp,
        },
        "shap": payload,
        "provenance": {
            "expression_sha256": pp.sha256_file(args.expression),
            "labels_sha256": pp.sha256_file(args.labels),
            "validation_ids_head": [samples[i] for i in va[:5]],
        },
        "manifest": manifest,
    }
    ts = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    state = state_from_pipeline(fit, genes, len(va), args.seed)
    state_path = out / f"frozen_preprocessing_state_{ts}.json"
    state.save(state_path)
    p = out / f"validation466_shap_pathway_{ts}.json"
    p.write_text(json.dumps(result, indent=2), encoding="utf-8")
    print(
        json.dumps(
            {
                "wrote": str(p),
                "state": str(state_path),
                "val_roc_auc_ensemble": payload["val_roc_auc_ensemble"],
                "top5": [r["hgnc_symbol"] for r in top_rows[:5]],
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
