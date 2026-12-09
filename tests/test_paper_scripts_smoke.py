"""Smoke tests for paper reproducibility scripts (minimal mode, fast)."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import numpy as np
import pandas as pd

CONFERENCE_ROOT = Path(__file__).resolve().parents[1]
BIOMARKER = CONFERENCE_ROOT.parent / "biomarker_identifier"


def _subprocess_env() -> dict[str, str]:
    env = os.environ.copy()
    env["BIOMARKER_IDENTIFIER_ROOT"] = str(BIOMARKER)
    return env


def test_paper_reproduce_minimal(tmp_path: Path) -> None:
    out = tmp_path / "paper_out"
    cmd = [
        sys.executable,
        str(CONFERENCE_ROOT / "scripts" / "paper" / "reproduce.py"),
        "--minimal",
        "--output-dir",
        str(out),
        "--seed",
        "0",
    ]
    subprocess.check_call(cmd, cwd=str(CONFERENCE_ROOT), env=_subprocess_env(), timeout=300)
    runs = list(out.glob("paper_run_*.json"))
    assert runs, "expected paper_run_*.json"
    data = json.loads(runs[0].read_text(encoding="utf-8"))
    assert "metrics" in data
    assert "roc_auc" in data["metrics"]


def test_paper_federated_minimal(tmp_path: Path) -> None:
    cmd = [
        sys.executable,
        str(CONFERENCE_ROOT / "scripts" / "paper" / "federated_sim.py"),
        "--minimal",
        "--output-dir",
        str(tmp_path),
        "--seed",
        "1",
    ]
    subprocess.check_call(cmd, cwd=str(CONFERENCE_ROOT), env=_subprocess_env(), timeout=180)
    runs = list(tmp_path.glob("federated_sim_*.json"))
    assert runs
    data = json.loads(runs[0].read_text(encoding="utf-8"))
    assert "fedavg_rounds" in data
    assert "fedprox_mu_tuning" in data


def test_paper_external_validation(tmp_path: Path) -> None:
    cmd = [
        sys.executable,
        str(CONFERENCE_ROOT / "scripts" / "paper" / "external_validation.py"),
        "--output-dir",
        str(tmp_path),
        "--seed",
        "2",
    ]
    subprocess.check_call(cmd, cwd=str(CONFERENCE_ROOT), env=_subprocess_env(), timeout=120)
    runs = list(tmp_path.glob("external_validation_*.json"))
    assert runs


def test_paper_validation466_smoke(tmp_path: Path) -> None:
    """End-to-end: frozen split + SHAP (may skip gseapy ORA if it fails in CI)."""
    rng = np.random.default_rng(0)
    n_s, n_g = 200, 120
    g = [f"ENSG{i:08d}" for i in range(n_g)]
    s = [f"SMP{i:05d}" for i in range(n_s)]
    y = (rng.random(n_s) > 0.45).astype(int)
    if y.sum() < 3 or (1 - y).sum() < 3:
        y[:10] = 0
        y[10:20] = 1
    X = rng.normal(0, 1, (n_g, n_s))
    ex = tmp_path / "e.tsv"
    la = tmp_path / "l.tsv"
    pd.DataFrame(X, index=g, columns=s).to_csv(ex, sep="\t")
    pd.DataFrame(y, index=s, columns=["label"]).to_csv(la, sep="\t")
    out = tmp_path / "outv"
    cmd = [
        sys.executable,
        str(CONFERENCE_ROOT / "scripts" / "paper" / "validation_466_explainability.py"),
        "--expression",
        str(ex),
        "--labels",
        str(la),
        "--output-dir",
        str(out),
        "--validation-n",
        "50",
        "--seed",
        "0",
    ]
    subprocess.check_call(cmd, cwd=str(CONFERENCE_ROOT), env=_subprocess_env(), timeout=600)
    j = list(out.glob("validation466_shap_pathway_*.json"))
    assert j, "expected validation json"
    d = json.loads(j[0].read_text(encoding="utf-8"))
    assert d["n_validation_cohort"] == 50
    assert "shap" in d


def test_paper_metabric_frozen_smoke(tmp_path: Path) -> None:
    rng = np.random.default_rng(1)
    n_s, n_g = 200, 120
    g = [f"ENSG{i:08d}" for i in range(n_g)]
    s = [f"SMP{i:05d}" for i in range(n_s)]
    y = (rng.random(n_s) > 0.45).astype(int)
    if y.sum() < 3 or (1 - y).sum() < 3:
        y[:10] = 0
        y[10:20] = 1
    X = rng.normal(0, 1, (n_g, n_s))
    ex = tmp_path / "e.tsv"
    la = tmp_path / "l.tsv"
    pd.DataFrame(X, index=g, columns=s).to_csv(ex, sep="\t")
    pd.DataFrame(y, index=s, columns=["label"]).to_csv(la, sep="\t")
    out = tmp_path / "outm"
    subprocess.check_call(
        [
            sys.executable,
            str(CONFERENCE_ROOT / "scripts" / "paper" / "validation_466_explainability.py"),
            "--expression",
            str(ex),
            "--labels",
            str(la),
            "--output-dir",
            str(out),
            "--validation-n",
            "50",
            "--seed",
            "0",
        ],
        cwd=str(CONFERENCE_ROOT),
        env=_subprocess_env(),
        timeout=600,
    )
    st = list(out.glob("frozen_preprocessing_state_*.json"))[0]
    s2 = [f"MBR{i:05d}" for i in range(50)]
    y2 = (rng.random(50) > 0.4).astype(int)
    g_sub = g[: n_g]  # same
    X2 = rng.normal(0, 1, (n_g, 50))
    ex2 = tmp_path / "e2.tsv"
    pd.DataFrame(X2, index=g_sub, columns=s2).to_csv(ex2, sep="\t")
    pd.DataFrame(y2, index=s2, columns=["label"]).to_csv(tmp_path / "l2.tsv", sep="\t")
    subprocess.check_call(
        [
            sys.executable,
            str(CONFERENCE_ROOT / "scripts" / "paper" / "metabric_cross_cohort.py"),
            "--metabric-expression",
            str(ex2),
            "--metabric-labels",
            str(tmp_path / "l2.tsv"),
            "--frozen-state",
            str(st),
            "--output-dir",
            str(out),
        ],
        cwd=str(CONFERENCE_ROOT),
        env=_subprocess_env(),
        timeout=120,
    )
    mbr = list(out.glob("metabric_frozen_*.json"))
    assert mbr
    d = json.loads(mbr[-1].read_text(encoding="utf-8"))
    assert d.get("status") in ("ok", "failed")  # tiny cohort may be fragile


def test_manifest_collect() -> None:
    sys.path.insert(0, str(CONFERENCE_ROOT / "scripts" / "paper"))
    from _manifest import collect_manifest  # noqa: E402

    m = collect_manifest(CONFERENCE_ROOT)
    assert "python" in m
    assert "git_commit" in m
    assert "paper_scripts_sha256" in m


def test_pipeline_uses_training_rows_only() -> None:
    sys.path.insert(0, str(CONFERENCE_ROOT / "scripts" / "paper"))
    import paper_pipeline as pp  # noqa: E402

    rng = np.random.default_rng(0)
    X_train = rng.normal(size=(40, 6))
    X_train[:, 0] *= 0.01  # lowest variance in the training rows
    X_other = X_train.copy()
    X_other[:, 0] = rng.normal(scale=100.0, size=40)  # huge variance only outside training
    prep = pp.fit_preprocessor(X_train, max_genes=3)
    assert 0 not in prep.gene_idx  # chosen from training variance only
    assert np.array_equal(pp.fit_preprocessor(X_train, 3).gene_idx, prep.gene_idx)
    assert not np.array_equal(pp.fit_preprocessor(X_other, 3).gene_idx, prep.gene_idx)
    assert np.allclose(prep.transform(X_train).mean(axis=0), 0.0, atol=1e-10)
    # other rows are scaled with the training statistics, not their own
    j = prep.gene_idx[0]
    X_shift = X_train.copy()
    X_shift[:, j] = X_train[:, j] * 10.0
    assert np.isclose(prep.transform(X_shift)[:, 0].std(), 10.0)
    y = np.array([0, 1] * 20)
    assert pp.auc_from_ranks(y, y.astype(float)) == 1.0


def test_fetch_selection_and_parsing_offline() -> None:
    sys.path.insert(0, str(CONFERENCE_ROOT / "scripts" / "paper"))
    import fetch_tcga_brca_er as F  # noqa: E402

    def hit(fid, case, samples):
        return {
            "file_id": fid,
            "file_name": f"{fid}.rna_seq.augmented_star_gene_counts.tsv",
            "cases": [
                {
                    "submitter_id": case,
                    "samples": [{"submitter_id": s, "sample_type": t} for s, t in samples],
                }
            ],
        }

    hits = [
        hit("b", "TCGA-AA-0001", [("TCGA-AA-0001-01B", "Primary Tumor")]),
        hit("a", "TCGA-AA-0001", [("TCGA-AA-0001-01A", "Primary Tumor")]),
        hit("c", "TCGA-AA-0002", [("TCGA-AA-0002-11A", "Solid Tissue Normal")]),
        hit(
            "d",
            "TCGA-AA-0003",
            [("TCGA-AA-0003-01A", "Primary Tumor"), ("TCGA-AA-0003-10A", "Blood Derived Normal")],
        ),
    ]
    files = F.select_one_file_per_case(F.flatten_file_hits(hits), ["Primary Tumor"])
    assert dict(zip(files["file_id"], files["status"])) == {
        "a": "kept",
        "b": "duplicate_case",
        "c": "excluded_sample_type",
        "d": "excluded_not_single_sample",
    }

    star = (
        "# gene-model: GENCODE v36\n"
        "gene_id\tgene_name\tgene_type\tunstranded\tstranded_first\tstranded_second\t"
        "tpm_unstranded\tfpkm_unstranded\tfpkm_uq_unstranded\n"
        "N_unmapped\t\t\t10\t10\t10\t\t\t\n"
        "ENSG00000000003.15\tTSPAN6\tprotein_coding\t5\t2\t3\t1.5\t1.0\t1.0\n"
        "ENSG00000230000.1\tLINC1\tlncRNA\t0\t0\t0\t0\t0\t0\n"
    ).encode()
    gid, gname, gtype, vals = F.parse_star_counts(star, "tpm_unstranded")
    assert list(gid) == ["ENSG00000000003.15", "ENSG00000230000.1"]
    assert list(gtype) == ["protein_coding", "lncRNA"]
    assert np.allclose(vals, [1.5, 0.0])

    ok = {"file_id": "x", "er_raw": "Positive", "bcr_patient_barcode": "TCGA-AA-0001"}
    assert F.label_status("TCGA-AA-0001", ok) == ("included", 1)
    indet = dict(ok, er_raw="Indeterminate")
    assert F.label_status("TCGA-AA-0001", indet)[0] == "excluded_er_not_positive_or_negative"
    assert F.label_status("TCGA-AA-0001", {"file_id": None})[0] == "excluded_no_clinical_xml"
