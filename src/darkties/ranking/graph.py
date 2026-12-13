"""Forum interaction graph in the form the ranking methods use (sparse adjacency, degrees, transition matrix).

Undirected, without weights and loops (as in E6). Persona identifiers are `forum:nick`, so graphs of several forums
never share nodes.
"""

import csv

import numpy as np
from scipy import sparse

from darkties.common.io import fail


class Graph:
    """Edge list (CSV with columns source, target) of one forum.

    Attributes: forum; idx {persona: node index}; nodes [persona by index]; A symmetric 0/1 adjacency (CSR);
    deg degrees; M column-stochastic transition matrix (columns of nodes with edges); dangling nodes without edges."""

    def __init__(self, path, forum):
        idx, src, dst = {}, [], []
        with open(path, encoding="utf-8-sig", newline="") as f:
            for w in csv.DictReader(f):
                u, v = f"{forum}:{w['source']}", f"{forum}:{w['target']}"
                for x in (u, v):
                    if x not in idx:
                        idx[x] = len(idx)
                if u != v:
                    src.append(idx[u])
                    dst.append(idx[v])
        self.forum, self.idx = forum, idx
        self.nodes = [None] * len(idx)
        for p, i in idx.items():
            self.nodes[i] = p
        n = len(idx)
        A = sparse.coo_matrix((np.ones(len(src)), (src, dst)), shape=(n, n)).tocsr()
        A = ((A + A.T) > 0).astype(float).tocsr()
        self.A = A
        self.deg = np.asarray(A.sum(1)).ravel()
        inv = np.divide(1.0, self.deg, out=np.zeros(n), where=self.deg > 0)
        self.M = (A @ sparse.diags(inv)).tocsr()  # column-stochastic (columns of nodes with edges)
        self.dangling = self.deg == 0


def load_graphs(items):
    """["forum=path", ...] (command-line --graph values) → {forum: Graph}."""
    graphs = {}
    for s in items:
        if "=" not in s:
            fail(f"--graph {s!r}: expected forum=path")
        forum, sc = s.split("=", 1)
        graphs[forum] = Graph(sc, forum)
    return graphs
