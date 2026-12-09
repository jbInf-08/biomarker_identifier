#!/usr/bin/env python3
"""
Standalone FedAvg / FedProx simulation for the paper (logistic regression, synthetic data).

Both algorithms use the same local objective, optimizer and step budget; they differ only
in FedProx's proximal term:

  local loss_k(w) = mean cross-entropy on client k + (lam / 2) * ||coef||^2
                    [+ (mu / 2) * ||w - w_global||^2 for FedProx]

with lam = 1 / N (N = all training rows), so the sample-weighted sum of the client losses
equals the objective of the centralized baseline, scikit-learn LogisticRegression(C=1) on
the pooled training data. Each round every client starts from the current global weights,
runs ``--local-steps`` L-BFGS iterations, and the server takes the sample-weighted average.

Two partitions of the same training data are simulated: IID with unequal client sizes, and
label-skewed (per-class Dirichlet proportions). The simulation checks that the aggregation
converges toward the centralized solution; it says nothing about privacy.

Usage:
  python scripts/paper/federated_sim.py --output-dir paper_output --seed 42
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Tuple

import numpy as np
from scipy.optimize import minimize
from scipy.special import expit
from sklearn.datasets import make_classification
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import roc_auc_score
from sklearn.model_selection import train_test_split

from _repo_paths import CONFERENCE_ROOT

sys.path.insert(0, str(CONFERENCE_ROOT / "scripts" / "paper"))
from _manifest import collect_manifest, write_manifest  # noqa: E402

N_CLIENTS = 5
SIZE_TEMPLATE = np.array([200, 230, 185, 245, 237], dtype=float)


def _loss_and_grad(
    w: np.ndarray,
    X: np.ndarray,
    y: np.ndarray,
    lam: float,
    w_global: np.ndarray,
    mu: float,
) -> Tuple[float, np.ndarray]:
    b, coef = w[0], w[1:]
    p = expit(X @ coef + b)
    eps = 1e-12
    ce = -np.mean(y * np.log(p + eps) + (1 - y) * np.log(1 - p + eps))
    r = (p - y) / len(y)
    grad = np.concatenate([[r.sum()], X.T @ r])
    loss = ce + 0.5 * lam * float(coef @ coef)
    grad[1:] += lam * coef
    if mu > 0:
        diff = w - w_global
        loss += 0.5 * mu * float(diff @ diff)
        grad += mu * diff
    return float(loss), grad


def local_update(
    w_global: np.ndarray, X: np.ndarray, y: np.ndarray, lam: float, mu: float, steps: int
) -> np.ndarray:
    res = minimize(
        _loss_and_grad,
        w_global.copy(),
        args=(X, y, lam, w_global, mu),
        jac=True,
        method="L-BFGS-B",
        options={"maxiter": steps},
    )
    return res.x


def federated_rounds(
    X_train: np.ndarray,
    y_train: np.ndarray,
    X_test: np.ndarray,
    y_test: np.ndarray,
    partitions: List[np.ndarray],
    rounds: int,
    mu: float,
    lam: float,
    steps: int,
) -> List[float]:
    w_global = np.zeros(1 + X_train.shape[1])
    counts = np.array([len(p) for p in partitions], dtype=float)
    history: List[float] = []
    for _ in range(rounds):
        updates = [
            local_update(w_global, X_train[p], y_train[p], lam, mu, steps) for p in partitions
        ]
        w_global = sum((c / counts.sum()) * u for c, u in zip(counts, updates))
        p_test = expit(X_test @ w_global[1:] + w_global[0])
        history.append(float(roc_auc_score(y_test, p_test)))
    return history


def iid_partitions(n: int, rng: np.random.Generator) -> List[np.ndarray]:
    idx = rng.permutation(n)
    sizes = np.round(SIZE_TEMPLATE / SIZE_TEMPLATE.sum() * n).astype(int)
    sizes[-1] = n - int(sizes[:-1].sum())
    bounds = np.concatenate([[0], np.cumsum(sizes)])
    return [np.sort(idx[bounds[i] : bounds[i + 1]]) for i in range(N_CLIENTS)]


def label_skew_partitions(
    y: np.ndarray, alpha: float, rng: np.random.Generator
) -> List[np.ndarray]:
    parts: List[List[int]] = [[] for _ in range(N_CLIENTS)]
    for c in np.unique(y):
        members = rng.permutation(np.flatnonzero(y == c))
        share = rng.dirichlet(alpha * np.ones(N_CLIENTS))
        cuts = (np.cumsum(share)[:-1] * len(members)).astype(int)
        for k, chunk in enumerate(np.split(members, cuts)):
            parts[k].extend(chunk.tolist())
    return [np.sort(np.asarray(p, dtype=int)) for p in parts]


def run_setting(
    X_train, y_train, X_test, y_test, parts, rounds, lam, steps, mu_list
) -> Dict[str, Any]:
    fedavg = federated_rounds(X_train, y_train, X_test, y_test, parts, rounds, 0.0, lam, steps)
    tuning = {}
    for mu in mu_list:
        hist = federated_rounds(X_train, y_train, X_test, y_test, parts, rounds, mu, lam, steps)
        tuning[str(mu)] = {"rounds_roc_auc": hist, "final_roc_auc": hist[-1]}
    return {
        "client_sizes": [int(len(p)) for p in parts],
        "client_class1_fraction": [float(np.mean(y_train[p])) if len(p) else None for p in parts],
        "fedavg_rounds": fedavg,
        "fedprox_mu_tuning": tuning,
    }


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--output-dir", type=Path, default=CONFERENCE_ROOT / "paper_output")
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--rounds", type=int, default=20)
    ap.add_argument("--local-steps", type=int, default=5,
                    help="L-BFGS iterations per client per round")
    ap.add_argument("--label-skew-alpha", type=float, default=0.5,
                    help="Dirichlet concentration for the label-skewed partition")
    ap.add_argument("--fedprox-mu-grid", type=str, default="0.001,0.01,0.1,1.0",
                    help="Comma-separated FedProx proximal weights")
    ap.add_argument("--quick", action="store_true")
    ap.add_argument("--minimal", action="store_true", help="Smaller data, 3 rounds (CI)")
    args = ap.parse_args()
    if args.minimal:
        args.quick = True
        args.rounds = 3
    elif args.quick and args.rounds == 20:
        args.rounds = 8
    mu_list = [0.01] if args.minimal else [
        float(x) for x in args.fedprox_mu_grid.split(",") if x.strip()
    ]

    out = args.output_dir.resolve()
    out.mkdir(parents=True, exist_ok=True)
    manifest = collect_manifest(CONFERENCE_ROOT)
    manifest["federated_sim"] = {"seed": args.seed, "rounds": args.rounds,
                                 "command": " ".join(sys.argv)}
    write_manifest(out / "paper_manifest.json", manifest)

    n = 600 if args.quick else 1097
    n_feat = 80 if args.quick else 120
    X, y = make_classification(
        n_samples=n, n_features=n_feat, n_informative=40, random_state=args.seed
    )
    X_train, X_test, y_train, y_test = train_test_split(
        X, y, test_size=0.2, stratify=y, random_state=args.seed
    )
    lam = 1.0 / len(y_train)

    central = LogisticRegression(C=1.0, max_iter=5000).fit(X_train, y_train)
    base_auc = float(roc_auc_score(y_test, central.predict_proba(X_test)[:, 1]))

    rng = np.random.default_rng(args.seed)
    iid = run_setting(
        X_train, y_train, X_test, y_test, iid_partitions(len(y_train), rng),
        args.rounds, lam, args.local_steps, mu_list,
    )
    skew = run_setting(
        X_train, y_train, X_test, y_test,
        label_skew_partitions(y_train, args.label_skew_alpha, rng),
        args.rounds, lam, args.local_steps, mu_list,
    )
    default_mu = "0.01" if "0.01" in iid["fedprox_mu_tuning"] else str(mu_list[0])

    result: Dict[str, Any] = {
        "setup": {
            "data": f"make_classification(n_samples={n}, n_features={n_feat}, "
            f"n_informative=40, random_state={args.seed}); stratified 80/20 split",
            "n_clients": N_CLIENTS,
            "rounds": args.rounds,
            "local_steps_lbfgs": args.local_steps,
            "l2_lambda": lam,
            "label_skew_alpha": args.label_skew_alpha,
            "fedprox_mu_grid": mu_list,
            "centralized": "LogisticRegression(C=1) on the pooled training rows",
        },
        "centralized_roc_auc": base_auc,
        # IID partition (kept at the top level for figures.py and older readers)
        "fedavg_rounds": iid["fedavg_rounds"],
        "fedprox_rounds": iid["fedprox_mu_tuning"][default_mu]["rounds_roc_auc"],
        "fedprox_mu_tuning": iid["fedprox_mu_tuning"],
        "iid": iid,
        "label_skew": skew,
        "note": "Synthetic data; measures convergence of the aggregation only, not privacy.",
        "manifest": manifest,
    }
    ts = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    path = out / f"federated_sim_{ts}.json"
    path.write_text(json.dumps(result, indent=2), encoding="utf-8")
    print(json.dumps({
        "wrote": str(path),
        "centralized_auc": base_auc,
        "fedavg_final_iid": iid["fedavg_rounds"][-1],
        "fedavg_final_label_skew": skew["fedavg_rounds"][-1],
    }, indent=2))


if __name__ == "__main__":
    main()
