"""
Evaluation protocol shared by the paper scripts (reproduce.py,
validation_466_explainability.py, frozen_preprocessing.py).

Every step that learns anything from the data is fit on training samples only:

1. Stratified train/test split of the labeled samples (default 80/20, seed 42).
2. Missing values, if any, are filled with the training median of each gene.
3. Variance filter: the ``max_genes`` genes with the largest variance across the
   training samples, computed on the scale written by fetch_tcga_brca_er.py
   (log2(TPM + 1) for the paper cohort) and before standardization.
4. Standardization: StandardScaler fit on the training samples.
5. Supervised feature selection on the standardized training data. Five scores are
   available (mutual information, ANOVA F, chi-squared on min-max scaled values,
   random-forest impurity importance, |coefficient| of an L1-penalized logistic
   regression) plus their rank-sum (Borda) consensus; the top ``k`` genes are kept.
   ``variance_only`` skips this step and keeps every variance-filtered gene.
6. A classifier with fixed hyperparameters (nothing is tuned on these data):
   logistic regression, random forest, XGBoost, or their soft-voting ensemble.

reproduce.py calls the same functions on the outer split, inside every
cross-validation fold, for every label permutation and for every stability
subsample, so no fold ever sees statistics computed from its held-out samples.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Sequence, Tuple

import numpy as np
import pandas as pd
from scipy.stats import binomtest, rankdata
from sklearn.ensemble import RandomForestClassifier, VotingClassifier
from sklearn.feature_selection import chi2, f_classif, mutual_info_classif
from sklearn.linear_model import LogisticRegression
from sklearn.model_selection import StratifiedKFold, train_test_split
from sklearn.preprocessing import MinMaxScaler, StandardScaler

MAX_VARIANCE_GENES = 5000
TOP_K = 50
TEST_SIZE = 0.2

SELECTORS: Tuple[str, ...] = ("mi", "f_test", "chi2", "rf_importance", "l1_logreg")
CONSENSUS = "consensus5"
NO_SELECTION = "variance_only"
FEATURE_SETS: Tuple[str, ...] = SELECTORS + (CONSENSUS, NO_SELECTION)
CLASSIFIERS: Tuple[str, ...] = ("lr", "rf", "xgb", "ensemble")
MAIN_SELECTOR = "mi"
MAIN_CLASSIFIER = "ensemble"

FEATURE_SET_LABELS = {
    "mi": "Mutual information",
    "f_test": "ANOVA F-test",
    "chi2": "Chi-squared (min-max scaled)",
    "rf_importance": "Random-forest importance",
    "l1_logreg": "L1 logistic regression |coef|",
    CONSENSUS: "Five-method rank-sum consensus",
    NO_SELECTION: "No supervised selection (all variance-filtered genes)",
}
CLASSIFIER_LABELS = {
    "lr": "Logistic regression",
    "rf": "Random forest",
    "xgb": "XGBoost",
    "ensemble": "Soft-voting ensemble (LR + RF + XGBoost)",
}

# Fixed hyperparameters, recorded in every run JSON.
CLASSIFIER_PARAMS = {
    "lr": {"penalty": "l2", "C": 1.0, "solver": "lbfgs", "max_iter": 2000},
    "rf": {"n_estimators": 200},
    "xgb": {
        "n_estimators": 100,
        "max_depth": 4,
        "learning_rate": 0.1,
        "subsample": 0.9,
        "colsample_bytree": 0.8,
        "eval_metric": "logloss",
    },
    "ensemble": {"voting": "soft", "members": ["lr", "rf", "xgb"]},
}
SELECTOR_PARAMS = {
    "mi": {"estimator": "sklearn mutual_info_classif", "n_neighbors": 3},
    "f_test": {"estimator": "sklearn f_classif"},
    "chi2": {"estimator": "sklearn chi2 on MinMaxScaler output (fit on training rows)"},
    "rf_importance": {"n_estimators": 100, "importance": "mean decrease in impurity"},
    "l1_logreg": {"penalty": "l1", "C": 1.0, "solver": "liblinear", "max_iter": 2000},
    CONSENSUS: {
        "rule": "sum of the five per-method ranks (average ranks for ties); "
        "top-k by rank sum",
        "methods": list(SELECTORS),
    },
}


# ---------------------------------------------------------------- data


def align_expression_labels(
    expr: pd.DataFrame, lab: pd.Series
) -> Tuple[np.ndarray, np.ndarray, List[str], List[str]]:
    """Samples x genes matrix and labels, in the column order of ``expr``."""
    lab = lab[~lab.index.duplicated(keep="first")]
    labeled = set(lab.index)
    samples = [c for c in expr.columns if c in labeled]
    if not samples:
        raise ValueError("No sample ids are shared by the expression and label files")
    X = expr.loc[:, samples].T.to_numpy(dtype=np.float64)
    y = lab.loc[samples].to_numpy().astype(int)
    return X, y, [str(s) for s in samples], [str(g) for g in expr.index]


def load_dataset(
    expression: Path, labels: Path
) -> Tuple[np.ndarray, np.ndarray, List[str], List[str]]:
    expr = pd.read_csv(expression, sep="\t", index_col=0)
    lab = pd.read_csv(labels, sep="\t", index_col=0).iloc[:, 0]
    return align_expression_labels(expr, lab)


def load_gene_symbols(expression: Path) -> Dict[str, str]:
    """gene_id -> gene_name from genes.tsv written next to expression.tsv, if any."""
    path = Path(expression).with_name("genes.tsv")
    if not path.is_file():
        return {}
    g = pd.read_csv(path, sep="\t", dtype=str)
    if "gene_id" not in g.columns or "gene_name" not in g.columns:
        return {}
    return dict(zip(g["gene_id"], g["gene_name"]))


def sha256_file(path: Path, chunk: int = 1 << 20) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for block in iter(lambda: fh.read(chunk), b""):
            h.update(block)
    return h.hexdigest()


# ---------------------------------------------------------------- splits


def split_train_test(
    y: np.ndarray, test_size: float | int = TEST_SIZE, seed: int = 42
) -> Tuple[np.ndarray, np.ndarray]:
    """Stratified holdout; returns index arrays into ``y``."""
    idx = np.arange(len(y))
    tr, te = train_test_split(idx, test_size=test_size, stratify=y, random_state=seed)
    return np.asarray(tr), np.asarray(te)


def stratified_folds(
    y: np.ndarray, n_splits: int, seed: int
) -> List[Tuple[np.ndarray, np.ndarray]]:
    skf = StratifiedKFold(n_splits=n_splits, shuffle=True, random_state=seed)
    return [(a, b) for a, b in skf.split(np.zeros(len(y)), y)]


def stratified_subsample(
    y: np.ndarray, fraction: float, rng: np.random.Generator
) -> np.ndarray:
    """Indices of a class-stratified subsample drawn without replacement."""
    parts = []
    for c in np.unique(y):
        members = np.flatnonzero(y == c)
        n_c = max(1, int(round(fraction * len(members))))
        parts.append(rng.choice(members, size=n_c, replace=False))
    return np.sort(np.concatenate(parts))


# ---------------------------------------------------------------- preprocessing


@dataclass
class Preprocessor:
    """Training-only imputation values, variance-filtered genes and scaler."""

    gene_idx: np.ndarray  # columns of the input matrix kept by the variance filter
    medians: np.ndarray  # training medians of those genes (used only for NaNs)
    mean_: np.ndarray  # training mean of those genes
    scale_: np.ndarray  # training SD (ddof=0) of those genes; 1.0 where SD = 0

    def transform(self, X_raw: np.ndarray) -> np.ndarray:
        Z = X_raw[:, self.gene_idx]
        if np.isnan(Z).any():
            Z = np.where(np.isnan(Z), self.medians, Z)
        return (Z - self.mean_) / self.scale_


def fit_preprocessor(
    X_train_raw: np.ndarray, max_genes: int = MAX_VARIANCE_GENES
) -> Preprocessor:
    X = X_train_raw
    d = X.shape[1]
    med = np.zeros(d)
    if np.isnan(X).any():
        med = np.nanmedian(X, axis=0)
        med = np.where(np.isnan(med), 0.0, med)
        X = np.where(np.isnan(X), med, X)
    if max_genes and d > max_genes:
        var = X.var(axis=0)
        order = np.argsort(-var, kind="stable")
        gene_idx = np.sort(order[:max_genes])
    else:
        gene_idx = np.arange(d)
    sc = StandardScaler().fit(X[:, gene_idx])
    return Preprocessor(
        gene_idx=gene_idx,
        medians=med[gene_idx],
        mean_=np.asarray(sc.mean_, dtype=np.float64),
        scale_=np.asarray(sc.scale_, dtype=np.float64),
    )


# ---------------------------------------------------------------- selection


def selector_scores(
    Z: np.ndarray,
    y: np.ndarray,
    seed: int,
    methods: Iterable[str] = SELECTORS,
    n_jobs: int = 1,
    timings: Optional[Dict[str, float]] = None,
) -> Dict[str, np.ndarray]:
    """Per-gene scores (higher = more relevant) on standardized training data."""
    import time

    out: Dict[str, np.ndarray] = {}
    for m in methods:
        t0 = time.perf_counter()
        if m == "mi":
            s = mutual_info_classif(Z, y, random_state=seed)
        elif m == "f_test":
            s = f_classif(Z, y)[0]
        elif m == "chi2":
            s = chi2(MinMaxScaler().fit_transform(Z), y)[0]
        elif m == "rf_importance":
            rf = RandomForestClassifier(
                n_estimators=SELECTOR_PARAMS["rf_importance"]["n_estimators"],
                random_state=seed,
                n_jobs=n_jobs,
            ).fit(Z, y)
            s = rf.feature_importances_
        elif m == "l1_logreg":
            lr = LogisticRegression(
                penalty="l1",
                C=1.0,
                solver="liblinear",
                max_iter=2000,
                random_state=seed,
            ).fit(Z, y)
            s = np.abs(lr.coef_.ravel())
        else:
            raise ValueError(f"unknown selector: {m}")
        out[m] = np.nan_to_num(np.asarray(s, dtype=np.float64), nan=0.0)
        if timings is not None:
            timings[f"select_{m}"] = time.perf_counter() - t0
    return out


def consensus_scores(scores: Dict[str, np.ndarray]) -> np.ndarray:
    """Rank-sum (Borda) of the five selector scores; ties share the average rank."""
    missing = [m for m in SELECTORS if m not in scores]
    if missing:
        raise ValueError(f"consensus needs all five selectors; missing {missing}")
    return np.sum([rankdata(scores[m], method="average") for m in SELECTORS], axis=0)


def top_k(scores: np.ndarray, k: int) -> np.ndarray:
    """Indices of the k highest scores (ties broken by position), in column order."""
    s = np.asarray(scores, dtype=np.float64)
    k = min(int(k), len(s))
    order = np.argsort(-s, kind="stable")
    return np.sort(order[:k])


def feature_sets_from_scores(
    scores: Dict[str, np.ndarray], k: int, n_columns: int
) -> Dict[str, np.ndarray]:
    sets = {m: top_k(scores[m], k) for m in SELECTORS if m in scores}
    if all(m in scores for m in SELECTORS):
        sets[CONSENSUS] = top_k(consensus_scores(scores), k)
    sets[NO_SELECTION] = np.arange(n_columns)
    return sets


def select_columns(
    Z: np.ndarray, y: np.ndarray, selector: str, seed: int, k: int, n_jobs: int = 1
) -> np.ndarray:
    """Columns of standardized training data kept by one feature-set rule."""
    if selector == NO_SELECTION:
        return np.arange(Z.shape[1])
    if selector == CONSENSUS:
        return top_k(consensus_scores(selector_scores(Z, y, seed, SELECTORS, n_jobs)), k)
    return top_k(selector_scores(Z, y, seed, (selector,), n_jobs)[selector], k)


# ---------------------------------------------------------------- models


def make_classifier(name: str, seed: int, n_jobs: int = 1):
    try:
        from xgboost import XGBClassifier
    except ImportError as e:  # the protocol needs all three members
        raise RuntimeError("xgboost is required (see requirements-paper.txt)") from e
    p = CLASSIFIER_PARAMS
    lr = LogisticRegression(
        C=p["lr"]["C"], max_iter=p["lr"]["max_iter"], random_state=seed
    )
    rf = RandomForestClassifier(
        n_estimators=p["rf"]["n_estimators"], random_state=seed, n_jobs=n_jobs
    )
    xgb = XGBClassifier(
        n_estimators=p["xgb"]["n_estimators"],
        max_depth=p["xgb"]["max_depth"],
        learning_rate=p["xgb"]["learning_rate"],
        subsample=p["xgb"]["subsample"],
        colsample_bytree=p["xgb"]["colsample_bytree"],
        eval_metric=p["xgb"]["eval_metric"],
        random_state=seed,
        n_jobs=n_jobs,
    )
    if name == "lr":
        return lr
    if name == "rf":
        return rf
    if name == "xgb":
        return xgb
    if name == "ensemble":
        return VotingClassifier([("lr", lr), ("rf", rf), ("xgb", xgb)], voting="soft")
    raise ValueError(f"unknown classifier: {name}")


@dataclass
class FittedPipeline:
    prep: Preprocessor
    selected: np.ndarray  # columns of prep.transform() output
    model: object
    selector: str
    classifier: str

    def transform(self, X_raw: np.ndarray) -> np.ndarray:
        return self.prep.transform(X_raw)[:, self.selected]

    def predict_proba(self, X_raw: np.ndarray) -> np.ndarray:
        return self.model.predict_proba(self.transform(X_raw))[:, 1]

    @property
    def selected_input_columns(self) -> np.ndarray:
        """Selected genes as column indices of the input matrix."""
        return self.prep.gene_idx[self.selected]


def fit_pipeline(
    X_train_raw: np.ndarray,
    y_train: np.ndarray,
    seed: int,
    selector: str = MAIN_SELECTOR,
    classifier: str = MAIN_CLASSIFIER,
    max_genes: int = MAX_VARIANCE_GENES,
    k: int = TOP_K,
    n_jobs: int = 1,
) -> FittedPipeline:
    prep = fit_preprocessor(X_train_raw, max_genes)
    Z = prep.transform(X_train_raw)
    sel = select_columns(Z, y_train, selector, seed, k, n_jobs)
    model = make_classifier(classifier, seed, n_jobs).fit(Z[:, sel], y_train)
    return FittedPipeline(prep, sel, model, selector, classifier)


def evaluate_all_configs(
    X_train_raw: np.ndarray,
    y_train: np.ndarray,
    X_test_raw: np.ndarray,
    seed: int,
    max_genes: int = MAX_VARIANCE_GENES,
    k: int = TOP_K,
    feature_sets: Sequence[str] = FEATURE_SETS,
    classifiers: Sequence[str] = CLASSIFIERS,
    n_jobs: int = 1,
    timings: Optional[Dict[str, float]] = None,
) -> Tuple[Dict[Tuple[str, str], np.ndarray], Preprocessor, Dict[str, np.ndarray]]:
    """Fit every (feature set, classifier) pair on one split; return test scores.

    Preprocessing and selector scores are computed once per split and shared by
    all pairs, which is equivalent to refitting them for each pair.
    """
    import time

    t0 = time.perf_counter()
    prep = fit_preprocessor(X_train_raw, max_genes)
    t1 = time.perf_counter()
    Ztr = prep.transform(X_train_raw)
    Zte = prep.transform(X_test_raw)
    t2 = time.perf_counter()
    needed = [m for m in SELECTORS if m in feature_sets or CONSENSUS in feature_sets]
    scores = selector_scores(Ztr, y_train, seed, needed, n_jobs, timings)
    t3 = time.perf_counter()
    sets = feature_sets_from_scores(scores, k, Ztr.shape[1])
    if timings is not None:
        timings["variance_filter_and_scaler_fit"] = t1 - t0
        timings["transform_train_and_test"] = t2 - t1
        timings["all_selector_scores"] = t3 - t2
    out: Dict[Tuple[str, str], np.ndarray] = {}
    for fs in feature_sets:
        cols = sets[fs]
        for clf in classifiers:
            ta = time.perf_counter()
            m = make_classifier(clf, seed, n_jobs).fit(Ztr[:, cols], y_train)
            tb = time.perf_counter()
            out[(fs, clf)] = m.predict_proba(Zte[:, cols])[:, 1]
            tc = time.perf_counter()
            if timings is not None:
                timings[f"fit_{fs}_{clf}"] = tb - ta
                timings[f"predict_{fs}_{clf}"] = tc - tb
    return out, prep, sets


# ---------------------------------------------------------------- statistics


def auc_from_ranks(y: np.ndarray, s: np.ndarray) -> float:
    """ROC AUC as the Mann-Whitney statistic (ties count one half)."""
    y = np.asarray(y).astype(int)
    n1 = int(y.sum())
    n0 = len(y) - n1
    if n1 == 0 or n0 == 0:
        return float("nan")
    r = rankdata(s, method="average")
    return float((r[y == 1].sum() - n1 * (n1 + 1) / 2.0) / (n0 * n1))


def stratified_bootstrap_indices(
    y: np.ndarray, n_boot: int, rng: np.random.Generator
) -> np.ndarray:
    """n_boot x n index matrix; each row resamples each class with replacement."""
    i0 = np.flatnonzero(y == 0)
    i1 = np.flatnonzero(y == 1)
    rows = [
        np.concatenate([rng.choice(i0, size=len(i0)), rng.choice(i1, size=len(i1))])
        for _ in range(n_boot)
    ]
    return np.vstack(rows)


def bootstrap_aucs(y: np.ndarray, s: np.ndarray, boot_idx: np.ndarray) -> np.ndarray:
    """AUC on every bootstrap row (class sizes are fixed by the stratified draw)."""
    Y = y[boot_idx]
    S = s[boot_idx]
    n1 = int(Y[0].sum())
    n0 = Y.shape[1] - n1
    R = rankdata(S, method="average", axis=1)
    return ((R * (Y == 1)).sum(axis=1) - n1 * (n1 + 1) / 2.0) / (n0 * n1)


def mcnemar_exact(y: np.ndarray, pred_a: np.ndarray, pred_b: np.ndarray) -> Dict[str, float]:
    """Exact (binomial) McNemar test on the discordant pairs."""
    ca = pred_a == y
    cb = pred_b == y
    b = int(np.sum(ca & ~cb))
    c = int(np.sum(~ca & cb))
    p = 1.0 if b + c == 0 else float(binomtest(min(b, c), b + c, 0.5).pvalue)
    return {
        "a_correct_b_wrong": b,
        "a_wrong_b_correct": c,
        "both_correct": int(np.sum(ca & cb)),
        "both_wrong": int(np.sum(~ca & ~cb)),
        "p_value": p,
    }


def jaccard(a: Iterable[int], b: Iterable[int]) -> float:
    sa, sb = set(int(x) for x in a), set(int(x) for x in b)
    u = len(sa | sb)
    return 1.0 if u == 0 else len(sa & sb) / u


def pairwise_jaccard(sets: List[np.ndarray]) -> Tuple[float, float, int]:
    vals = [
        jaccard(sets[i], sets[j])
        for i in range(len(sets))
        for j in range(i + 1, len(sets))
    ]
    if not vals:
        return float("nan"), float("nan"), 0
    return float(np.mean(vals)), float(np.std(vals)), len(vals)


# ---------------------------------------------------------------- parallel tasks
# Module-level so joblib workers can import them by name.


def cv_fold_task(
    X_train_raw: np.ndarray,
    y_train: np.ndarray,
    fit_idx: np.ndarray,
    val_idx: np.ndarray,
    seed: int,
    max_genes: int,
    k: int,
) -> Dict[str, float]:
    """All (feature set, classifier) AUCs for one fold; everything refit on fit_idx."""
    scores, _, _ = evaluate_all_configs(
        X_train_raw[fit_idx],
        y_train[fit_idx],
        X_train_raw[val_idx],
        seed,
        max_genes=max_genes,
        k=k,
        n_jobs=1,
    )
    yv = y_train[val_idx]
    return {f"{fs}|{clf}": auc_from_ranks(yv, s) for (fs, clf), s in scores.items()}


def permutation_task(
    Z_train: np.ndarray,
    y_train: np.ndarray,
    Z_test: np.ndarray,
    y_test: np.ndarray,
    perm_seed: int,
    seed: int,
    k: int,
    selector: str = MAIN_SELECTOR,
    classifier: str = MAIN_CLASSIFIER,
) -> float:
    """Test AUC after refitting selection + classifier on permuted training labels."""
    y_perm = np.random.default_rng(perm_seed).permutation(y_train)
    cols = select_columns(Z_train, y_perm, selector, seed, k, n_jobs=1)
    m = make_classifier(classifier, seed, n_jobs=1).fit(Z_train[:, cols], y_perm)
    return auc_from_ranks(y_test, m.predict_proba(Z_test[:, cols])[:, 1])


def stability_task(
    X_train_raw: np.ndarray,
    y_train: np.ndarray,
    sub_idx: np.ndarray,
    seed: int,
    max_genes: int,
    k: int,
) -> Dict[str, List[int]]:
    """Top-k sets (input column indices) per selector on one training subsample."""
    Xs, ys = X_train_raw[sub_idx], y_train[sub_idx]
    prep = fit_preprocessor(Xs, max_genes)
    Z = prep.transform(Xs)
    sets = feature_sets_from_scores(selector_scores(Z, ys, seed, SELECTORS, 1), k, Z.shape[1])
    return {m: prep.gene_idx[sets[m]].tolist() for m in SELECTORS + (CONSENSUS,)}
