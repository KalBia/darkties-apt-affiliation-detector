"""Strata of the fold evaluation (protocol §7, docs/evaluation_protocol.md); used by darkties.evaluation.runner.

Every test persona of every fold gets strata that do not depend on the method: block tier (gold / silver) and, with the
forum graph (--graph), the tercile of seed centrality (mean degree percentile of the seeds in the forum graph: < 1/3,
< 2/3, ≥ 2/3 [Prediction]), reachability (path to some seed) and a direct tie to a seed. Results are reported for every
value of every stratum, descriptive only. Seed curve (scheme curve): values by number of seed blocks, without a test.
"""

import numpy as np
from scipy.sparse.csgraph import connected_components
from scipy.stats import rankdata

from darkties.evaluation.fold_scores import describe


class Structure:
    """Degree percentiles and connected components of one forum graph."""

    def __init__(self, G):
        self.G = G
        n = len(G.nodes)
        self.perc = (rankdata(G.deg) - 1) / max(n - 1, 1)
        _, self.comp = connected_components(G.A, directed=False)

    def strata(self, seeds, persona):
        G = self.G
        zi = [G.idx[p] for p in seeds if p in G.idx]
        c = float(np.sum([self.perc[i] for i in zi]) / len(seeds)) if seeds else 0.0
        terc = "low" if c < 1 / 3 else ("medium" if c < 2 / 3 else "high")
        t = G.idx.get(persona)
        reach = t is not None and any(self.comp[t] == self.comp[i] for i in zi)
        adj = t is not None and bool(zi) and G.A[t, zi].nnz > 0
        return {"seed_centrality": terc, "reachable": "yes" if reach else "no", "tie_to_seed": "yes" if adj else "no"}


def persona_strata(units, man, folds, meta, graphs):
    """(unit, fold, test persona) → strata (independent of the method): block tier and, when the forum graph is
    given, seed centrality, reachability and a direct tie to a seed."""
    struct = {f: Structure(G) for f, G in graphs.items()}
    strata = {}
    for u in units:
        f_ = man["units"][u]["forum"]
        for fid, d in folds[u].items():
            for p, b in d["test"]:
                ws = {"tier": meta[u][b]["tier"]}
                if f_ in struct:
                    ws.update(struct[f_].strata(d["seed"], p))
                strata[(u, fid, p)] = ws
    return strata


def strata_summary(ws, metrics):
    """Descriptive values for every value of every stratum key."""
    st = {}
    for key in sorted({k for r in ws for k in r["w"]}):
        for v in sorted({r["w"].get(key) for r in ws} - {None}):
            sub = [r for r in ws if r["w"].get(key) == v]
            st.setdefault(key, {})[v] = {
                "rows": len(sub),
                "blocks": len({(r["u"], r["b"]) for r in sub}),
                **describe(sub, metrics),
            }
    return st


def seed_curve(ws, metrics):
    """Scheme curve: descriptive values by number of seed blocks."""
    return {
        str(k): {"rows": len(sub), "units": len({r["u"] for r in sub}), **describe(sub, metrics)}
        for k in sorted({r["s"] for r in ws})
        for sub in [[r for r in ws if r["s"] == k]]
    }
