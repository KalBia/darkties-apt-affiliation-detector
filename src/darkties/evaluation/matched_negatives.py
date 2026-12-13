"""Matched negatives of the fold evaluation (H1: "matched non-affiliated personas"; protocol §6); used by
darkties.evaluation.runner.

--features F.csv: for each test persona --per-positive [5] negatives from its fold, greedy, Mahalanobis distance on
log1p features (Stuart 2010; darkties.evaluation.metrics.match); statistic = share of matched negatives with a lower
score (tie 1/2), the same aggregation as the other metrics (darkties.evaluation.fold_scores); permutation of the
positive within each set; balance |SMD| < 0.25, variances 0.5–2 (darkties.evaluation.metrics.balance). Matching does
not depend on the method.
"""

import csv
import math

import numpy as np

from darkties.common.io import fail
from darkties.evaluation.fold_scores import weights
from darkties.evaluation.metrics import balance, match
from darkties.ranking.baselines import fold_seed


def read_features(path):
    """Features for matched negatives: ({persona: values}, column names); values must be finite and >= 0."""
    features = {}
    with open(path, encoding="utf-8-sig", newline="") as fh:
        r = csv.DictReader(fh)
        cols = [k for k in r.fieldnames if k != "persona"]
        for w in r:
            v = [float(w[k]) for k in cols]
            if any(x < 0 or not math.isfinite(x) for x in v):
                fail(f"{path}: features must be finite and >= 0")
            features[w["persona"]] = v
    return features, cols


def matched_sets(units, pop, folds, schemes, features, cols, per_positive, seed):
    """Matched negatives of every given scheme: {scheme: [(unit, fold, positive, [negatives])]}, and the balance
    diagnostics of the matching per scheme. The random generator of a fold is seeded from (unit, fold, seed + 3)."""
    msets, bal = {}, {}
    for s in schemes:
        zs, Xp, Xd, pool = [], [], [], {}
        for u in units:
            for fid, d in sorted(folds[u].items()):
                if d["scheme"] != s:
                    continue
                zi, test = set(d["seed"]), {p for p, _ in d["test"]}
                E = [p for p in pop[u] if p not in zi and p not in d["excl"] and p in features]
                X = np.log1p(np.array([features[p] for p in E])) if E else np.zeros((0, len(cols)))
                lp = [i for i, p in enumerate(E) if p in test]
                ln = [i for i, p in enumerate(E) if p not in test]
                if not lp or len(ln) < per_positive:
                    continue
                rng = np.random.default_rng(fold_seed(u, fid, seed + 3))
                for i, chosen in match(X, lp, ln, per_positive, rng):
                    zs.append((u, fid, E[i], [E[j] for j in chosen]))
                    Xp.append(X[i])
                    Xd.extend(X[j] for j in chosen)
                for j in ln:
                    pool[E[j]] = X[j]
        msets[s] = zs
        if zs:
            Xall = np.vstack([np.array(Xp), np.array(list(pool.values())), np.array(Xd)])
            npz, npl = len(Xp), len(pool)
            sets_ = [
                (i, np.arange(npz + npl + i * per_positive, npz + npl + (i + 1) * per_positive)) for i in range(npz)
            ]
            bal[s] = balance(Xall, list(range(npz)), list(range(npz, npz + npl)), sets_, cols)
    return msets, bal


def matched_test(zs, flds, nperm, bal, seed):
    """Weighted share of matched negatives with a lower score than their positive (tie 1/2) and its permutation test
    (generator seeded with seed + 1). flds: {(unit, fold): fold_scores.Fold} of the method."""
    zs = [z for z in zs if (z[0], z[1]) in flds]
    pseudo = [{"u": u, "b": next(b for p, b, _ in flds[(u, fid)].test if p == pp)} for u, fid, pp, _ in zs]
    w = weights(pseudo)
    S = np.array([[flds[(u, fid)].score(pp), *[flds[(u, fid)].score(q) for q in neg]] for u, fid, pp, neg in zs])
    c = S.shape[1] - 1
    F = ((S[:, :, None] > S[:, None, :]).sum(2) + 0.5 * ((S[:, :, None] == S[:, None, :]).sum(2) - 1)) / c
    obs = float(w @ F[:, 0])
    rng = np.random.default_rng(seed + 1)
    pr = F[np.arange(len(zs)), rng.integers(0, c + 1, size=(nperm, len(zs)))] @ w
    return {
        "sets": len(zs),
        "negatives_per_positive": c,
        "value": obs,
        "p_perm": (1 + int((pr >= obs - 1e-12).sum())) / (nperm + 1),
        "random_mean": float(pr.mean()),
        "balance": bal,
        "balance_within_thresholds": all(v["within_thresholds"] for v in bal.values()),
    }
