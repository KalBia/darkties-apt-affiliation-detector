"""Statistical helpers shared by the evaluation runner and the experiment analyses."""

import math

import numpy as np


def holm(p):
    """Holm step-down adjusted p-values (Holm 1979), in the order of `p`; list of floats, capped at 1."""
    p = np.asarray(p, float)
    order = np.argsort(p)
    adj, run = np.empty(len(p)), 0.0
    for i, j in enumerate(order):
        run = max(run, (len(p) - i) * p[j])
        adj[j] = min(run, 1.0)
    return adj.tolist()


def mean_ci(rows, col):
    """Mean of column `col` over the rows (dicts) and the half-width of its 95% interval (1.96·sd/√n)."""
    n = len(rows)
    xs = [float(x[col]) for x in rows]
    m = sum(xs) / n
    sd = math.sqrt(sum((x - m) ** 2 for x in xs) / (n - 1)) if n > 1 else 0
    return m, 1.96 * sd / math.sqrt(n)
