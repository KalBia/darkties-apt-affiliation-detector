"""Metric values of one method in one fold and their aggregation — evaluation protocol v0 §6
(docs/evaluation_protocol.md); used by darkties.evaluation.runner.

METRICS per test persona in its fold. Evaluated population = forum population − seeds − excluded personas.
Ties = expected value over a random order of the tie (McSherry and Najork, ECIR 2008).
  R@k     recall in top-k: probability that the persona is among the first k (protocol §1: R@50 primary outcome,
          decided 2026-12-10; Kloumann, Ugander and Kleinberg, PNAS 2017 — recall on held-out members).
  AUC     share of the other personas of the evaluated population with a lower score (tie = 1/2); other test
          personas counted as negatives (difference of order 1/N).
  R@FPb   recall at a budget of b false alarms: P(fewer than b non-test personas precede the persona) — H3 "matched
          false-positive budgets" [Prediction: definition to agree with E4a]; descriptive only (no test).
AGGREGATION [Prediction, protocol §6]: persona → block (mean over occurrences) → unit (mean over blocks) → overall
(mean over units). Every actor (block) weighs the same within a unit, every unit the same overall.

A row (one test persona in one fold) is a dict: u (unit), f (fold id), b (block), p (persona), x ({metric: value}),
s (number of seed blocks), w ({stratum key: value}).
"""

import csv
import math
import os
from collections import Counter, defaultdict

import numpy as np

from darkties.common.io import fail


def read_ranking(path):
    if not os.path.exists(path):
        raise FileNotFoundError(path)
    d = {}
    with open(path, encoding="utf-8-sig", newline="") as f:
        r = csv.DictReader(f)
        if not r.fieldnames or "persona" not in r.fieldnames or "score" not in r.fieldnames:
            fail(f"{path}: expected columns persona,score")
        for w in r:
            p = w["persona"]
            if p in d:
                fail(f"{path}: repeated persona")
            try:
                x = float(w["score"])
            except ValueError:
                fail(f"{path}: score is not a number")
            if not math.isfinite(x):
                fail(f"{path}: score infinite or NaN")
            d[p] = x
    return d


def persona_counts(w_E, w_t):
    """Number of personas of the evaluated population (w_E, contains the persona) with a higher and an equal score
    (excluding the persona itself)."""
    return int((w_E > w_t).sum()), int((w_E == w_t).sum()) - 1


def hit(k, above, tie):
    return np.clip(k - above, 0, tie + 1) / (tie + 1)


class Fold:
    """One fold × one method: metric values for EVERY persona of the evaluated population (for the conditional test)
    and for the test personas."""

    def __init__(self, pop, d, ranking, k_list, fp_list):
        seeds, excl = set(d["seed"]), d["excl"]
        E = [p for p in pop if p not in seeds and p not in excl]
        pos = {p: i for i, p in enumerate(E)}
        missing = [p for p, _ in d["test"] if p not in pos]
        if missing:
            raise ValueError(f"test personas outside the evaluated population: {len(missing)}")
        self.n = n = len(E)
        w = np.array([ranking.get(p, -np.inf) for p in E])
        self._rk = ranking
        order = np.argsort(-w, kind="stable")
        s = w[order]
        new = np.ones(n, bool)
        new[1:] = s[1:] != s[:-1]
        gid = np.cumsum(new) - 1
        start = np.flatnonzero(new)
        size = np.diff(np.append(start, n))
        g = np.empty(n, np.int64)
        g[order] = gid
        above, tie = start[g], size[g] - 1
        self.arr = {f"R@{k}": hit(k, above, tie) for k in k_list}
        self.arr["AUC"] = (n - 1 - above - tie + 0.5 * tie) / max(n - 1, 1)
        self.test = [(p, b, pos[p]) for p, b in d["test"]]
        ti = np.array([i for _, _, i in self.test])
        wt = w[ti]
        self.fp = {}
        for b in fp_list:
            v = []
            for j, i in enumerate(ti):
                others = np.delete(wt, j)
                s_neg = above[i] - int((others > w[i]).sum())
                t_neg = tie[i] - int((others == w[i]).sum())
                v.append(float(np.clip(b - s_neg, 0, t_neg + 1) / (t_neg + 1)))
            self.fp[f"R@FP{b}"] = v

    def score(self, p):
        return self._rk.get(p, -np.inf)


def weights(rows):
    """Aggregation weights of the rows: 1 / units / blocks of the unit / occurrences of the block."""
    n_ub = Counter((r["u"], r["b"]) for r in rows)
    B_u = Counter(u for u, _ in n_ub)
    U = len(B_u)
    return np.array([1.0 / U / B_u[r["u"]] / n_ub[(r["u"], r["b"])] for r in rows])


def block_values(rows, m):
    """{(unit, block): mean of metric m over the block's rows}."""
    s, n = defaultdict(float), Counter()
    for r in rows:
        s[(r["u"], r["b"])] += r["x"][m]
        n[(r["u"], r["b"])] += 1
    return {k: s[k] / n[k] for k in s}


def describe(rows, metrics):
    """Aggregated value of every metric (weights above)."""
    w = weights(rows)
    return {m: float(w @ np.array([r["x"][m] for r in rows])) for m in metrics}
