"""Statistical helpers shared by the evaluation runner and the E6 analyses."""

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
