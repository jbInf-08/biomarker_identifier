#!/usr/bin/env python3
"""
Build the TCGA-BRCA estrogen-receptor (ER) cohort used in the paper from the NCI GDC API.

Cohort definition
  * Files: project TCGA-BRCA, data type "Gene Expression Quantification", experimental
    strategy "RNA-Seq", workflow "STAR - Counts", sample type "Primary Tumor". The
    sample type is checked again on the returned metadata, and files linked to more
    than one sample are excluded.
  * One file per case: if a case has several primary-tumor files, the one with the
    lowest sample barcode, then the lowest file UUID, is kept (e.g. -01A before -01B).
  * Label: breast_carcinoma_estrogen_receptor_status in the case's BCR clinical XML.
    Positive -> 1, Negative -> 0. Cases with no clinical XML, an empty field, or any
    other value (e.g. Indeterminate) are excluded and listed in files_manifest.tsv.

Expression
  * The tpm_unstranded column of each STAR - Counts file (GENCODE v36). The four STAR
    summary rows (N_unmapped, N_multimapping, N_noFeature, N_ambiguous) are dropped.
  * --gene-types protein_coding (default) keeps genes by the gene_type annotation in
    the file itself, so no expression values are used to choose genes.
  * --log-norm log2_1p (default) writes log2(TPM + 1).
  * Genes that are constant across the final cohort are dropped. A gene that is
    constant on every sample is also constant on any training subset, so this has no
    effect on the training-only variance filter applied later by reproduce.py.
  * No other cross-sample step runs here. --max-genes > 0 restores the old variance
    filter over all samples; it is not used for the paper because it sees the samples
    that later form the test set.

Outputs (--out-dir)
  expression.tsv      genes x cases (log2(TPM + 1) by default)
  labels_er.tsv       case_id -> er_positive (0/1)
  genes.tsv           gene_id, gene_name, gene_type for the rows of expression.tsv
  files_manifest.tsv  every file returned by the query, with its inclusion status
  dataset_meta.json   query, GDC data release, counts at each step, processing order

Usage (from the conference repo root; network access to api.gdc.cancer.gov):
  python scripts/paper/fetch_tcga_brca_er.py --out-dir <dir>
  # If downloads or clinical lookups fail, rerun the same command with --reuse-cache;
  # finished files and labels are kept and only the missing ones are requested.

Then:
  python scripts/paper/reproduce.py --expression <dir>/expression.tsv \\
      --labels <dir>/labels_er.tsv --output-dir paper_output
"""

from __future__ import annotations

import argparse
import gzip
import hashlib
import io
import json
import os
import shutil
import sys
import time
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

import numpy as np
import pandas as pd
import requests

from _repo_paths import BIOMARKER_ROOT

GDC_FILES_URL = "https://api.gdc.cancer.gov/files"
GDC_DATA_URL = "https://api.gdc.cancer.gov/data"
GDC_STATUS_URL = "https://api.gdc.cancer.gov/status"
PROJECT = "TCGA-BRCA"
STAR_SUMMARY_PREFIX = "N_"
VALUE_COLUMNS = ("tpm_unstranded", "fpkm_unstranded", "fpkm_uq_unstranded", "unstranded")

_TRANSIENT_HTTP = {429, 500, 502, 503, 504}


# ---------------------------------------------------------------- HTTP helpers


def _with_retries(fn, *args, attempts: int = 5, base_delay_s: float = 2.0, **kwargs):
    """Call ``fn``; retry dropped or truncated connections, timeouts and 429/5xx."""
    for k in range(attempts):
        try:
            return fn(*args, **kwargs)
        except requests.exceptions.HTTPError as e:
            code = getattr(e.response, "status_code", None)
            if code not in _TRANSIENT_HTTP or k == attempts - 1:
                raise
        except (
            requests.exceptions.ConnectionError,
            requests.exceptions.Timeout,
            requests.exceptions.ChunkedEncodingError,  # download cut off mid-file
        ):
            if k == attempts - 1:
                raise
        time.sleep(base_delay_s * (2 ** k))


def _post_json(url: str, payload: Dict[str, Any], timeout_s: float) -> Dict[str, Any]:
    r = requests.post(
        url,
        data=json.dumps(payload),
        headers={"Content-Type": "application/json"},
        timeout=timeout_s,
    )
    r.raise_for_status()
    return r.json()


def _get_bytes(url: str, timeout_s: float) -> bytes:
    r = requests.get(url, timeout=timeout_s)
    r.raise_for_status()
    return r.content


def fetch_gdc_status(timeout_s: float = 60) -> Dict[str, Any]:
    """Snapshot of GDC API /status (includes the data release identifiers)."""
    r = requests.get(GDC_STATUS_URL, timeout=timeout_s)
    r.raise_for_status()
    blob = r.json()
    if not isinstance(blob, dict):
        return {}
    inner = blob.get("data")
    if isinstance(inner, dict) and inner:
        return dict(inner)
    return dict(blob)


def _format_data_release_version(val: Any) -> str:
    if val is None:
        return ""
    if isinstance(val, dict):
        rd = val.get("release_date")
        major, minor = val.get("major"), val.get("minor")
        if rd and major is not None:
            return f"{major}.{minor} ({rd})"
        if rd:
            return str(rd)
        return json.dumps(val, sort_keys=True)
    return str(val)


# ---------------------------------------------------------------- file selection


def expression_file_filters(workflow: str, sample_types: Sequence[str]) -> Dict[str, Any]:
    content: List[Dict[str, Any]] = [
        {"op": "in", "content": {"field": "cases.project.project_id", "value": [PROJECT]}},
        {
            "op": "in",
            "content": {"field": "files.data_type", "value": ["Gene Expression Quantification"]},
        },
        {"op": "in", "content": {"field": "files.experimental_strategy", "value": ["RNA-Seq"]}},
    ]
    if workflow:
        content.append(
            {"op": "in", "content": {"field": "analysis.workflow_type", "value": [workflow]}}
        )
    if sample_types:
        content.append(
            {
                "op": "in",
                "content": {"field": "cases.samples.sample_type", "value": list(sample_types)},
            }
        )
    return {"op": "and", "content": content}


def query_expression_files(
    filters: Dict[str, Any], page_size: int, timeout_s: float
) -> List[Dict[str, Any]]:
    """All matching files, sorted by file UUID, with case and sample metadata."""
    fields = "file_id,file_name,cases.submitter_id,cases.samples.submitter_id,cases.samples.sample_type"
    hits: List[Dict[str, Any]] = []
    start = 0
    while True:
        payload = {
            "filters": filters,
            "fields": fields,
            "format": "json",
            "size": page_size,
            "from": start,
            "sort": "file_id:asc",
        }
        blob = _with_retries(_post_json, GDC_FILES_URL, payload, timeout_s)
        data = blob.get("data", {})
        page = data.get("hits", [])
        hits.extend(page)
        total = int((data.get("pagination") or {}).get("total", len(hits)))
        start += len(page)
        if not page or start >= total:
            break
    return hits


def flatten_file_hits(hits: List[Dict[str, Any]]) -> pd.DataFrame:
    rows = []
    for h in hits:
        cases = h.get("cases") or []
        samples = [s for c in cases for s in (c.get("samples") or [])]
        rows.append(
            {
                "file_id": h.get("file_id") or h.get("id"),
                "file_name": h.get("file_name", ""),
                "case_id": cases[0].get("submitter_id", "") if cases else "",
                "sample_id": samples[0].get("submitter_id", "") if samples else "",
                "sample_type": samples[0].get("sample_type", "") if samples else "",
                "n_cases": len(cases),
                "n_samples": len(samples),
            }
        )
    cols = ["file_id", "file_name", "case_id", "sample_id", "sample_type", "n_cases", "n_samples"]
    return pd.DataFrame(rows, columns=cols)


def select_one_file_per_case(files: pd.DataFrame, sample_types: Sequence[str]) -> pd.DataFrame:
    """Add a ``status`` column: kept, duplicate_case, or an exclusion reason."""
    f = files.copy()
    f["status"] = "kept"
    multi = (f["n_cases"] != 1) | (f["n_samples"] != 1)
    f.loc[multi, "status"] = "excluded_not_single_sample"
    if sample_types:
        wrong = ~f["sample_type"].isin(list(sample_types)) & (f["status"] == "kept")
        f.loc[wrong, "status"] = "excluded_sample_type"
    ok = f["status"] == "kept"
    ranked = f[ok].sort_values(["case_id", "sample_id", "file_id"], kind="mergesort")
    dup = ranked.duplicated("case_id", keep="first")
    f.loc[ranked.index[dup.to_numpy()], "status"] = "duplicate_case"
    return f


# ---------------------------------------------------------------- expression


def parse_star_counts(
    content: bytes, value_column: str
) -> Tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """gene_id, gene_name, gene_type and values from one augmented STAR counts file."""
    if content[:2] == b"\x1f\x8b":
        content = gzip.decompress(content)
    df = pd.read_csv(io.BytesIO(content), sep="\t", comment="#", dtype=str)
    need = ["gene_id", "gene_name", "gene_type", value_column]
    missing = [c for c in need if c not in df.columns]
    if missing:
        raise ValueError(f"STAR counts file lacks columns {missing}; found {list(df.columns)}")
    df = df[~df["gene_id"].str.startswith(STAR_SUMMARY_PREFIX)]
    vals = pd.to_numeric(df[value_column], errors="coerce").to_numpy(dtype=np.float64)
    return (
        df["gene_id"].to_numpy(dtype=str),
        df["gene_name"].fillna("").to_numpy(dtype=str),
        df["gene_type"].fillna("").to_numpy(dtype=str),
        vals,
    )


def _atomic_save_npy(path: Path, arr: np.ndarray) -> None:
    tmp = path.with_name(path.name + ".tmp.npy")
    np.save(tmp, arr)
    os.replace(tmp, path)


def download_expression(
    file_ids: Sequence[str],
    cache_dir: Path,
    value_column: str,
    workers: int,
    timeout_s: float,
) -> Tuple[pd.DataFrame, List[str]]:
    """Download (or reuse) one value vector per file into ``cache_dir``.

    Returns the gene annotation (in file order) and the file ids that failed.
    Every cached vector is stored in the order of ``cache_dir/genes.tsv``.
    """
    cache_dir.mkdir(parents=True, exist_ok=True)
    ann_path = cache_dir / "genes.tsv"
    ann: Optional[pd.DataFrame] = (
        pd.read_csv(ann_path, sep="\t", dtype=str) if ann_path.is_file() else None
    )
    todo = [fid for fid in file_ids if not (cache_dir / f"{fid}.npy").is_file()]
    print(
        f"  {len(file_ids) - len(todo)} of {len(file_ids)} expression files already cached; "
        f"downloading {len(todo)}",
        flush=True,
    )

    def fetch(fid: str):
        content = _with_retries(_get_bytes, f"{GDC_DATA_URL}/{fid}", timeout_s)
        return parse_star_counts(content, value_column)

    failed: List[str] = []
    done = 0
    with ThreadPoolExecutor(max_workers=max(1, workers)) as ex:
        futures = {ex.submit(fetch, fid): fid for fid in todo}
        for fut in as_completed(futures):
            fid = futures[fut]
            try:
                gid, gname, gtype, vals = fut.result()
            except Exception as e:  # recorded and retried on the next --reuse-cache run
                print(f"  failed {fid}: {type(e).__name__}: {e}", flush=True)
                failed.append(fid)
                continue
            if ann is None:
                ann = pd.DataFrame({"gene_id": gid, "gene_name": gname, "gene_type": gtype})
                ann.to_csv(ann_path, sep="\t", index=False)
            if len(gid) != len(ann) or not np.array_equal(gid, ann["gene_id"].to_numpy(dtype=str)):
                vals = pd.Series(vals, index=gid).reindex(ann["gene_id"]).to_numpy(dtype=np.float64)
            _atomic_save_npy(cache_dir / f"{fid}.npy", vals)
            done += 1
            if done % 50 == 0:
                print(f"  expression files: {done}/{len(todo)} downloaded", flush=True)
    if ann is None:
        raise RuntimeError("No expression file could be downloaded")
    return ann, failed


def apply_log_norm(x: np.ndarray, mode: str) -> np.ndarray:
    if mode in ("none", "", "off"):
        return x
    x = np.clip(x, 0, None)
    if mode == "log1p":
        return np.log1p(x)
    if mode == "log2_1p":
        return np.log2(x + 1.0)
    raise ValueError(f"Unknown --log-norm mode: {mode!r}")


# ---------------------------------------------------------------- ER labels


def _gdc_clinical_file_for_case(case_id: str, timeout_s: float = 120) -> Optional[str]:
    """file_id of nationwidechildrens.org_clinical.*.xml for this case, if any."""
    query = {
        "filters": {
            "op": "and",
            "content": [
                {"op": "in", "content": {"field": "cases.submitter_id", "value": [case_id]}},
                {"op": "in", "content": {"field": "files.data_type", "value": ["Clinical Supplement"]}},
                {"op": "in", "content": {"field": "files.data_format", "value": ["BCR XML"]}},
            ],
        },
        "format": "json",
        "size": 20,
        "fields": "file_id,file_name",
    }
    hits = _post_json(GDC_FILES_URL, query, timeout_s).get("data", {}).get("hits", [])
    for h in hits:
        fn = h.get("file_name", "")
        if "nationwidechildrens.org_clinical." in fn and fn.endswith(".xml"):
            return h.get("file_id")
    return None


def _parse_case_and_er(xml_bytes: bytes) -> Tuple[Optional[str], Optional[str]]:
    """(bcr_patient_barcode, raw ER IHC text) from a BCR clinical XML."""
    try:
        root = ET.fromstring(xml_bytes)
    except ET.ParseError:
        return None, None
    case_id = None
    er = None
    for el in root.iter():
        tag = el.tag.split("}")[-1] if "}" in el.tag else el.tag
        if tag == "bcr_patient_barcode" and el.text:
            case_id = el.text.strip()
        if tag == "breast_carcinoma_estrogen_receptor_status" and el.text and el.text.strip():
            er = el.text.strip()
    return case_id, er


def er_to_binary(raw: Optional[str]) -> Optional[int]:
    if not raw:
        return None
    s = raw.strip().lower()
    if s == "positive":
        return 1
    if s == "negative":
        return 0
    return None


def fetch_er_lookups(
    case_ids: Sequence[str], cache_path: Path, timeout_s: float, workers: int
) -> Tuple[Dict[str, Dict[str, Any]], Dict[str, str]]:
    """Clinical-XML lookup per case, cached in ``cache_path``; returns (cache, failures)."""
    cache: Dict[str, Dict[str, Any]] = {}
    if cache_path.is_file():
        cache = json.loads(cache_path.read_text(encoding="utf-8"))
    todo = [c for c in case_ids if c not in cache]
    print(
        f"  {len(case_ids) - len(todo)} of {len(case_ids)} clinical lookups cached; "
        f"requesting {len(todo)}",
        flush=True,
    )

    def lookup(cid: str) -> Dict[str, Any]:
        fid = _with_retries(_gdc_clinical_file_for_case, cid, timeout_s=timeout_s)
        if not fid:
            return {"file_id": None, "er_raw": None, "bcr_patient_barcode": None}
        xml = _with_retries(_get_bytes, f"{GDC_DATA_URL}/{fid}", timeout_s)
        bid, er_raw = _parse_case_and_er(xml)
        return {"file_id": fid, "er_raw": er_raw, "bcr_patient_barcode": bid}

    def save() -> None:
        cache_path.write_text(json.dumps(cache, indent=1, sort_keys=True), encoding="utf-8")

    failed: Dict[str, str] = {}
    with ThreadPoolExecutor(max_workers=max(1, workers)) as ex:
        futures = {ex.submit(lookup, c): c for c in todo}
        for i, fut in enumerate(as_completed(futures), 1):
            cid = futures[fut]
            try:
                cache[cid] = fut.result()
            except Exception as e:
                failed[cid] = f"{type(e).__name__}: {e}"
            if i % 50 == 0:
                print(f"  clinical lookups: {i}/{len(todo)}", flush=True)
                save()
    save()
    return cache, failed


def label_status(case_id: str, hit: Dict[str, Any]) -> Tuple[str, Optional[int]]:
    if not hit.get("file_id"):
        return "excluded_no_clinical_xml", None
    if hit.get("bcr_patient_barcode") and hit["bcr_patient_barcode"] != case_id:
        return "excluded_barcode_mismatch", None
    raw = hit.get("er_raw")
    if not raw:
        return "excluded_er_missing", None
    b = er_to_binary(raw)
    if b is None:
        return "excluded_er_not_positive_or_negative", None
    return "included", b


# ---------------------------------------------------------------- main


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for block in iter(lambda: fh.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def main() -> int:
    ap = argparse.ArgumentParser(description="Fetch the TCGA-BRCA ER cohort from GDC")
    ap.add_argument(
        "--out-dir",
        type=Path,
        default=BIOMARKER_ROOT / "data" / "paper_datasets" / "tcga_brca_primary_er",
    )
    ap.add_argument("--workflow", default="STAR - Counts", help="GDC analysis.workflow_type")
    ap.add_argument("--sample-types", default="Primary Tumor",
                    help="Comma-separated GDC sample types to keep")
    ap.add_argument("--value-column", default="tpm_unstranded", choices=VALUE_COLUMNS)
    ap.add_argument("--gene-types", default="protein_coding",
                    help="Comma-separated GENCODE gene_type values to keep, or 'all'")
    ap.add_argument("--log-norm", default="log2_1p", choices=("none", "log1p", "log2_1p"))
    ap.add_argument("--max-genes", type=int, default=0,
                    help="Variance filter over ALL samples (0 = off; not used for the paper)")
    ap.add_argument("--samples", type=int, default=0,
                    help="Cap on cases, taken in file-UUID order (0 = all; for smoke tests)")
    ap.add_argument("--page-size", type=int, default=500)
    ap.add_argument("--workers", type=int, default=4, help="Parallel GDC downloads")
    ap.add_argument("--timeout", type=float, default=120.0, help="HTTP timeout (s)")
    ap.add_argument("--status-timeout", type=float, default=60.0)
    ap.add_argument("--raw-cache", type=Path, default=None,
                    help="Download cache (default: <out-dir>/gdc_raw)")
    ap.add_argument("--reuse-cache", action="store_true",
                    help="Keep files and labels cached by an earlier run and only request "
                    "the missing ones (without it the cache is cleared first)")
    args = ap.parse_args()

    out = args.out_dir.resolve()
    out.mkdir(parents=True, exist_ok=True)
    raw = (args.raw_cache or (out / "gdc_raw")).resolve()
    star_cache = raw / f"star_{args.value_column}"
    label_cache = raw / "clinical_er_cache.json"
    if not args.reuse_cache:
        if star_cache.is_dir():
            shutil.rmtree(star_cache)
        if label_cache.is_file():
            label_cache.unlink()
    raw.mkdir(parents=True, exist_ok=True)

    sample_types = [s.strip() for s in args.sample_types.split(",") if s.strip()]
    gene_types = [g.strip() for g in args.gene_types.split(",") if g.strip()]
    keep_all_types = gene_types == ["all"]

    print("Querying GDC status (data release)...", flush=True)
    try:
        gdc_status = fetch_gdc_status(args.status_timeout)
    except Exception as e:
        gdc_status = {"_error": str(e)}
    release = {
        k: gdc_status[k]
        for k in ("data_release", "data_release_version", "commit", "tag", "version")
        if k in gdc_status
    }

    print("Querying GDC for TCGA-BRCA STAR - Counts files...", flush=True)
    filters = expression_file_filters(args.workflow.strip(), sample_types)
    files = flatten_file_hits(query_expression_files(filters, args.page_size, args.timeout))
    if files.empty:
        raise SystemExit("GDC returned no files for the query")
    files = select_one_file_per_case(files, sample_types)
    kept = files[files["status"] == "kept"].sort_values("file_id", kind="mergesort")
    if args.samples and len(kept) > args.samples:
        capped = kept.index[args.samples:]
        files.loc[capped, "status"] = "excluded_sample_cap"
        kept = kept.iloc[: args.samples]
    print(
        f"  {len(files)} files returned; {len(kept)} cases after one-file-per-case selection",
        flush=True,
    )

    print("Looking up ER status in the clinical XML of each case...", flush=True)
    cases = kept["case_id"].tolist()
    lookups, label_failures = fetch_er_lookups(cases, label_cache, args.timeout, args.workers)
    if label_failures:
        for cid, msg in list(label_failures.items())[:10]:
            print(f"  failed {cid}: {msg}", flush=True)
        print(
            f"\nERROR: the clinical lookup failed for {len(label_failures)} case(s) after "
            "retries. Rerun the same command with --reuse-cache to retry only those.",
            flush=True,
        )
        return 1
    files["er_raw"] = ""
    files["er_positive"] = ""
    for idx, row in kept.iterrows():
        status, lab = label_status(row["case_id"], lookups[row["case_id"]])
        files.at[idx, "er_raw"] = lookups[row["case_id"]].get("er_raw") or ""
        if status == "included":
            files.at[idx, "er_positive"] = str(lab)
        else:
            files.at[idx, "status"] = status
    labeled = files[files["status"] == "kept"].copy()
    labeled["status"] = "included"
    files.loc[labeled.index, "status"] = "included"
    labeled = labeled.sort_values("case_id", kind="mergesort")
    print(f"  {len(labeled)} cases with ER Positive/Negative", flush=True)

    print("Downloading STAR - Counts files...", flush=True)
    ann, dl_failures = download_expression(
        labeled["file_id"].tolist(), star_cache, args.value_column, args.workers, args.timeout
    )
    if dl_failures:
        print(
            f"\nERROR: {len(dl_failures)} expression file(s) failed after retries. Rerun "
            "the same command with --reuse-cache to fetch only those.",
            flush=True,
        )
        return 1

    # Assemble genes x cases, restricted to the requested gene types.
    if keep_all_types:
        gmask = np.ones(len(ann), dtype=bool)
    else:
        gmask = ann["gene_type"].isin(gene_types).to_numpy()
    n_type = int(gmask.sum())
    mat = np.empty((n_type, len(labeled)), dtype=np.float64)
    for j, fid in enumerate(labeled["file_id"]):
        mat[:, j] = np.load(star_cache / f"{fid}.npy")[gmask]
    mat = apply_log_norm(mat, args.log_norm)
    n_nan = int(np.isnan(mat).sum())
    sd = np.nanstd(mat, axis=1)
    nonconst = sd > 0
    mat = mat[nonconst]
    ann_out = ann[gmask].iloc[np.flatnonzero(nonconst)].reset_index(drop=True)
    if args.max_genes and mat.shape[0] > args.max_genes:
        print(
            f"WARNING: --max-genes {args.max_genes} filters genes by variance over all "
            "samples, including those that later form the test set.",
            flush=True,
        )
        top = np.sort(np.argsort(-np.nanvar(mat, axis=1), kind="stable")[: args.max_genes])
        mat = mat[top]
        ann_out = ann_out.iloc[top].reset_index(drop=True)

    case_ids = labeled["case_id"].tolist()
    expr = pd.DataFrame(mat, index=ann_out["gene_id"].tolist(), columns=case_ids)
    expr.index.name = "gene_id"
    expr_path = out / "expression.tsv"
    labels_path = out / "labels_er.tsv"
    genes_path = out / "genes.tsv"
    manifest_path = out / "files_manifest.tsv"
    print(f"Writing {expr.shape[0]} genes x {expr.shape[1]} cases...", flush=True)
    expr.to_csv(expr_path, sep="\t", float_format="%.6g")
    pd.DataFrame(
        {"er_positive": labeled["er_positive"].astype(int).to_numpy()},
        index=pd.Index(case_ids, name="case_id"),
    ).to_csv(labels_path, sep="\t")
    ann_out.to_csv(genes_path, sep="\t", index=False)
    files.sort_values(["status", "case_id", "file_id"], kind="mergesort").to_csv(
        manifest_path, sep="\t", index=False
    )

    counts = files["status"].value_counts().to_dict()
    y = labeled["er_positive"].astype(int)
    meta = {
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "source": "NCI GDC API (TCGA-BRCA)",
        "gdc_api_base": "https://api.gdc.cancer.gov",
        "gdc_data_release": release,
        "gdc_data_release_note": str(
            release.get("data_release")
            or _format_data_release_version(release.get("data_release_version"))
            or ""
        ),
        "file_query_filters": filters,
        "file_query_sort": "file_id:asc",
        "selection_rules": [
            "files with exactly one case and one sample, of the requested sample type(s)",
            "one file per case: lowest sample barcode, then lowest file UUID",
            "ER label from breast_carcinoma_estrogen_receptor_status in the BCR clinical "
            "XML; only Positive (1) and Negative (0) kept",
        ],
        "sample_types": sample_types,
        "sample_cap": args.samples or None,
        "value_column": args.value_column,
        "gene_model": "GENCODE v36 (GDC harmonized STAR - Counts)",
        "gene_types": "all" if keep_all_types else gene_types,
        "expression_log_norm": args.log_norm,
        "expression_processing_order": [
            "drop STAR summary rows (N_*)",
            f"keep gene_type in {gene_types}" if not keep_all_types else "keep all gene types",
            f"log transform: {args.log_norm}",
            "drop genes constant across the cohort",
            f"variance filter over all samples: {'top ' + str(args.max_genes) if args.max_genes else 'off'}",
        ],
        "status_counts": {str(k): int(v) for k, v in counts.items()},
        "n_files_returned": int(len(files)),
        "n_cases_selected": int(len(kept)),
        "n_cases_labeled": int(len(labeled)),
        "class_counts_er_positive": {"0": int((y == 0).sum()), "1": int((y == 1).sum())},
        "n_genes_annotation": int(len(ann)),
        "n_genes_after_gene_type_filter": n_type,
        "n_genes_constant_dropped": int((~nonconst).sum()),
        "n_genes_written": int(expr.shape[0]),
        "n_missing_values": n_nan,
        "float_format": "%.6g",
        "expression_file": expr_path.name,
        "labels_file": labels_path.name,
        "genes_file": genes_path.name,
        "files_manifest": manifest_path.name,
        "sha256": {
            expr_path.name: _sha256(expr_path),
            labels_path.name: _sha256(labels_path),
        },
        "command": " ".join(sys.argv),
    }
    meta_path = out / "dataset_meta.json"
    meta_path.write_text(json.dumps(meta, indent=2), encoding="utf-8")
    print(json.dumps({k: meta[k] for k in (
        "gdc_data_release_note", "status_counts", "n_cases_labeled",
        "class_counts_er_positive", "n_genes_written")}, indent=2))
    print(f"\nWrote {expr_path}, {labels_path}, {genes_path}, {manifest_path}, {meta_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
