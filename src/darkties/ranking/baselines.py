"""Reference-method rankings for every fold — evaluation protocol v0 §8 (step 2 of 3: method).

Methods (as in E6, darkties.experiments.e6.injection: scores(); sources there — SybilRank NSDI 2012 §4.3, DP 4.4.1):
  random        random score (RNG from the seed and the fold identifier — repeatable);
  degree        degree in the graph (without seeds — reference point for the degree artefact, lesson 32);
  shortest      −(number of steps to the nearest seed); unreachable personas without a score (at the end);
  common        number of length-2 paths from the seeds (common neighbours with the seeds, with multiplicity),
                = A·A·1_seeds;
  ppr0.5, ppr0.85   personalised PageRank from the seeds (α = probability of continuing the walk, as alpha in
                networkx.pagerank; recommendation for decision 1: α = 0.5);
  ppr0.85_deg   PPR α = 0.85 divided by degree (sensitivity variant; not robust in E6).
Undirected graph, without weights and loops (as in E6). PPR computed by power iteration on a sparse matrix;
convergence ||x_t+1 − x_t||_1 < 1e-12; the mass of nodes without edges returns to the seeds (as by default in
networkx). Agreement with networkx.pagerank is checked by tests/test_folds_runner.py.

Input: directory from darkties.evaluation.folds (manifest.json) and forum graphs `--graph forum=edge_list.csv` (source, target).
Output: `<out>/<method>/<unit>/<fold_id>.csv` with columns `persona,score` (only graph nodes with a score; the rest of
the population = no score). The method gets only the fold's seeds — it does not read the test rows.

Usage:
    python -I -X utf8 -m darkties.ranking.baselines --folds data/folds --graph antichat=data/azsecure/graphs/antichat_eve_b.csv
        --out data/rankings [--methods ppr0.5,degree] [--schemes loo,block]
"""
import argparse, csv, hashlib, json, os, sys
import numpy as np
from scipy import sparse
from scipy.sparse.csgraph import dijkstra

METHODS = ["random", "degree", "shortest", "common", "ppr0.5", "ppr0.85", "ppr0.85_deg"]
SEED = 2026


def fail(msg):
    print("ERROR:", msg, file=sys.stderr)
    sys.exit(2)


class Graph:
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


def ppr(G, seeds, alpha, tol=1e-12, maxit=10000):
    n = len(G.nodes)
    e = np.zeros(n)
    e[seeds] = 1.0 / len(seeds)
    x = e.copy()
    for _ in range(maxit):
        xn = alpha * (G.M @ x + x[G.dangling].sum() * e) + (1 - alpha) * e
        if np.abs(xn - x).sum() < tol:
            return xn
        x = xn
    raise RuntimeError("PPR did not converge")


def rank(G, method, seeds, rng_seed):
    """seeds: graph node indices. Returns a score vector of length n (np.nan = no score)."""
    n = len(G.nodes)
    if method == "random":
        return np.random.default_rng(rng_seed).random(n)
    if method == "degree":
        return G.deg.copy()
    if not len(seeds):
        return np.full(n, np.nan)
    if method == "shortest":
        d = dijkstra(G.A, indices=list(seeds), unweighted=True, min_only=True)
        return np.where(np.isfinite(d), -d, np.nan)
    if method == "common":
        s = np.zeros(n)
        np.add.at(s, seeds, 1.0)
        return G.A @ (G.A @ s)
    if method in ("ppr0.5", "ppr0.85"):
        return ppr(G, seeds, float(method[3:]))
    if method == "ppr0.85_deg":
        return ppr(G, seeds, 0.85) / np.maximum(G.deg, 1)
    raise ValueError(f"unknown method {method!r}")


def fold_seed(unit, fold_id, seed=SEED):
    return int(hashlib.sha256(f"{seed}:{unit}:{fold_id}".encode()).hexdigest()[:16], 16)


def read_folds(path, schemes=None):
    """{fold_id: {"scheme", "seed": [...], "test": [(persona, block)], "excl": set, "seed_blocks"}}."""
    out = {}
    with open(path, encoding="utf-8-sig", newline="") as f:
        for w in csv.DictReader(f):
            if schemes and w["scheme"] not in schemes:
                continue
            d = out.setdefault(w["fold_id"], {"scheme": w["scheme"], "seed": [], "test": [], "excl": set(),
                                              "seed_blocks": int(w["seed_blocks"])})
            if w["role"] == "seed":
                d["seed"].append(w["persona"])
            elif w["role"] == "test":
                d["test"].append((w["persona"], w["block"]))
            else:
                d["excl"].add(w["persona"])
    return out


def load_graphs(items):
    graphs = {}
    for s in items:
        if "=" not in s:
            fail(f"--graph {s!r}: expected forum=path")
        forum, sc = s.split("=", 1)
        graphs[forum] = Graph(sc, forum)
    return graphs


def write_ranking(path, nodes, score):
    with open(path, "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(["persona", "score"])
        for p, x in zip(nodes, score):
            if not np.isnan(x):
                w.writerow([p, repr(float(x))])


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--folds", required=True)
    ap.add_argument("--graph", action="append", default=[])
    ap.add_argument("--out", required=True)
    ap.add_argument("--methods", default=",".join(METHODS))
    ap.add_argument("--schemes", default="loo,block,curve,evidence,document")
    a = ap.parse_args(argv)
    methods = [m for m in a.methods.split(",") if m]
    if set(methods) - set(METHODS):
        fail(f"unknown methods {sorted(set(methods) - set(METHODS))}")
    schemes = set(a.schemes.split(","))
    man = json.load(open(os.path.join(a.folds, "manifest.json"), encoding="utf-8"))
    graphs = load_graphs(a.graph)
    for unit, info in sorted(man["units"].items()):
        if info["forum"] not in graphs:
            fail(f"no graph for forum {info['forum']!r} (unit {unit})")
        G = graphs[info["forum"]]
        folds = read_folds(os.path.join(a.folds, unit, "folds.csv"), schemes)
        no_seed = 0
        for m in methods:
            d = os.path.join(a.out, m, unit)
            os.makedirs(d, exist_ok=True)
            for fid, fd in sorted(folds.items()):
                z = [G.idx[p] for p in fd["seed"] if p in G.idx]
                if not z and m == methods[0]:
                    no_seed += 1
                write_ranking(os.path.join(d, f"{fid}.csv"), G.nodes, rank(G, m, z, fold_seed(unit, fid)))
        print(f"{unit}: {len(folds)} folds × {len(methods)} methods; folds without a seed in the graph: {no_seed}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
