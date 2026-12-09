"""
Frozen preprocessing for applying the paper model's gene set to another cohort.

fit_frozen_paper_split() runs the same split and training-only steps as
reproduce.py (paper_pipeline.fit_pipeline with the main selector): variance filter
and StandardScaler fit on the training rows, then mutual-information top-k on the
standardized training data. FrozenPreprocessState keeps the selected genes with their
training mean and SD on the input scale (e.g. log2(TPM + 1)), so an external cohort
on the same scale can be standardized with the TCGA training statistics through
apply_frozen_to_expression().
"""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, List, Optional, Tuple, Union

import numpy as np
import pandas as pd

import paper_pipeline as pp

PAPER_TEST_SIZE: float = pp.TEST_SIZE
# Older runs held out a fixed number of samples; None means "use PAPER_TEST_SIZE".
PAPER_VALIDATION_N: Optional[int] = None
MAX_VARIANCE_GENES: int = pp.MAX_VARIANCE_GENES
TOP_K_FEATURES: int = pp.TOP_K


@dataclass
class FrozenPreprocessState:
    """Selected genes with their training mean/SD on the input expression scale."""

    top_gene_ids: List[str]  # order matches the columns of the transformed matrix
    train_col_mean: List[float]
    train_col_std: List[float]
    n_validation: int
    random_state: int
    top_k: int = TOP_K_FEATURES

    def save(self, path: Union[Path, str]) -> None:
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        Path(path).write_text(json.dumps(asdict(self), indent=2), encoding="utf-8")

    @classmethod
    def load(cls, path: Union[Path, str]) -> "FrozenPreprocessState":
        return cls(**json.loads(Path(path).read_text(encoding="utf-8")))


def state_from_pipeline(
    fit: pp.FittedPipeline, gene_ids: List[str], n_validation: int, random_state: int
) -> FrozenPreprocessState:
    cols = fit.selected_input_columns
    return FrozenPreprocessState(
        top_gene_ids=[gene_ids[c] for c in cols],
        train_col_mean=fit.prep.mean_[fit.selected].tolist(),
        train_col_std=fit.prep.scale_[fit.selected].tolist(),
        n_validation=int(n_validation),
        random_state=int(random_state),
        top_k=int(len(cols)),
    )


def fit_frozen_paper_split(
    expr: pd.DataFrame,
    lab: pd.Series,
    *,
    n_validation: Optional[int] = PAPER_VALIDATION_N,
    test_size: float = PAPER_TEST_SIZE,
    random_state: int = 42,
    max_genes: int = MAX_VARIANCE_GENES,
    top_k: int = TOP_K_FEATURES,
) -> Tuple[
    np.ndarray,
    np.ndarray,
    np.ndarray,
    np.ndarray,
    FrozenPreprocessState,
    List[Any],
    List[Any],
]:
    """Train/validation matrices on the selected genes, fit on training rows only.

    ``expr`` is genes x samples; sample ids must match ``lab.index``. The split is
    the one reproduce.py uses (stratified, ``test_size`` or ``n_validation`` held out).
    """
    X, y, samples, genes = pp.align_expression_labels(expr, lab)
    hold = n_validation if n_validation else test_size
    tr, va = pp.split_train_test(y, hold, random_state)
    fit = pp.fit_pipeline(
        X[tr], y[tr], random_state, selector=pp.MAIN_SELECTOR,
        classifier=pp.MAIN_CLASSIFIER, max_genes=max_genes, k=top_k,
    )
    state = state_from_pipeline(fit, genes, len(va), random_state)
    return (
        fit.transform(X[tr]),
        fit.transform(X[va]),
        y[tr],
        y[va],
        state,
        [samples[i] for i in tr],
        [samples[i] for i in va],
    )


def apply_frozen_to_expression(
    expr: pd.DataFrame,
    state: FrozenPreprocessState,
) -> Tuple[Optional[np.ndarray], List[str], str]:
    """Standardize ``state.top_gene_ids`` with the stored training mean/SD.

    Returns (samples x len(found)) array, list of found genes, status.
    """
    gidx = {str(g) for g in expr.index.astype(str)}
    found = [g for g in state.top_gene_ids if str(g) in gidx]
    if len(found) < max(10, len(state.top_gene_ids) // 3):
        return None, found, f"low_overlap_n={len(found)}"
    sub = expr.reindex(index=found)
    part = sub.apply(pd.to_numeric, errors="coerce").values.astype(np.float64)
    part = np.where(np.isfinite(part), part, 0.0)  # genes x samples
    if part.shape[0] != len(found):
        return None, found, "align_fail"
    Xh = part.T
    pos = {str(g): j for j, g in enumerate(state.top_gene_ids)}
    m = np.array([state.train_col_mean[pos[str(g)]] for g in found], dtype=float)
    s = np.array([state.train_col_std[pos[str(g)]] for g in found], dtype=float)
    s = np.where(s > 0, s, 1.0)
    if Xh.shape[1] != m.shape[0]:
        return None, found, "width_mismatch"
    return (Xh - m) / s, found, "ok"
