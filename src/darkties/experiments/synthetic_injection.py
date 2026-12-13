"""Semi-synthetic test of seed-based ranking with a synthetic regular group - method and results:
docs/feasibility_tests_2026-11.md §5.

Sources: group injection (regular graph d=4, g random edges to the host, many repetitions, AUC) - Cao et al.,
SybilRank, NSDI 2012, §6.1; seed-based ranking and PPR - Kloumann, Ugander, Kleinberg (arXiv:1607.03483); baselines
(shortest path, common neighbours, centrality), precision in the top-k and the permutation test - Design Proposal
4.4.1 and 4.2.2. P-value for precision in the top-k = hypergeometric distribution (exact permutation test).

Usage:
    python -I -X utf8 -m darkties.experiments.synthetic_injection data/azsecure/graphs/rutor_eve_b.csv \
        data/azsecure/synthetic_injection_rutor.csv
    python -I -X utf8 -m darkties.experiments.synthetic_injection data/azsecure/graphs/damagelab_eve_b.csv \
        data/azsecure/synthetic_injection_damagelab.csv 1,3,10,30,100
    python -I -X utf8 -m darkties.experiments.synthetic_injection data/azsecure/graphs/damagelab_eve_b.csv \
        data/azsecure/synthetic_injection_damagelab_embedded.csv 1,2,4 embedded

Parameters (s, g/s, k, alpha, repetitions) in the constants below - choices without a source marked [Prediction] in
the note.
"""

import csv
import sys
import time

import networkx as nx
import numpy as np
from scipy.stats import hypergeom, rankdata

S_LIST = [10, 30]  # group size [Prediction]
G_RATIO = [1, 3, 10]  # edges to the host per member [Prediction]
K_LIST = [1, 3, 5, 10]  # number of seeds [Prediction]
ALPHAS = [0.5, 0.85, 0.95]  # PPR: probability of continuing the walk (NetworkX alpha) - sensitivity
D = 4  # SybilRank §6.1
REPS = 50  # SybilRank: 100 - reduced [Prediction]
SEED = 2026


def read_graph(path):
    G = nx.Graph()
    with open(path, encoding="utf-8") as f:
        for r in csv.DictReader(f):
            G.add_edge(r["source"], r["target"])
    G = G.subgraph(max(nx.connected_components(G), key=len)).copy()
    return nx.convert_node_labels_to_integers(G)


def scores(H, seeds, rng):
    n = H.number_of_nodes()
    res = {}
    pers = {z: 1.0 for z in seeds}
    for a in ALPHAS:
        pr = nx.pagerank(H, alpha=a, personalization=pers, tol=1e-8)
        res[f"ppr_{a}"] = np.array([pr[i] for i in range(n)])
        if a == 0.85:  # degree normalisation - SybilRank §4.3 ("eliminating the node degree bias")
            res["ppr_0.85_by_degree"] = np.array([pr[i] / max(H.degree(i), 1) for i in range(n)])
    dist = nx.multi_source_dijkstra_path_length(H, seeds)
    res["shortest_path"] = np.array([-dist.get(i, 1e9) for i in range(n)], dtype=float)
    cn = np.zeros(n)
    for z in seeds:
        for w in H[z]:
            for v in H[w]:
                cn[v] += 1
    res["common_neighbours"] = cn
    res["degree"] = np.array([H.degree(i) for i in range(n)], dtype=float)
    res["random"] = rng.random(n)
    return res


def main():
    global G_RATIO
    inp, out = sys.argv[1:3]
    if len(sys.argv) > 3:  # optional: list of g/s, e.g. 30,100 (SybilRank: g increased until degradation)
        G_RATIO = [int(x) for x in sys.argv[3].split(",")]
    # mode: "attached" (default; new nodes + g edges, SybilRank) or "embedded" (group = s existing host personas + d
    # internal edges per member; planted partition, Kloumann et al.). In the embedded mode the column g_per_member
    # means d (internal degree of the group), and the list from argv[3] - the values of d.
    mode = sys.argv[4] if len(sys.argv) > 4 else "attached"
    G = read_graph(inp)
    n0 = G.number_of_nodes()
    print(f"host: {n0} nodes, {G.number_of_edges()} edges (largest component)", flush=True)
    rng = np.random.default_rng(SEED)
    fields = ["s", "g_per_member", "k", "rep", "method", "p10", "p50", "auc", "pval10", "pval50"]
    with open(out, "w", encoding="utf-8", newline="") as f:
        wr = csv.DictWriter(f, fieldnames=fields)
        wr.writeheader()
        for s in S_LIST:
            for gr in G_RATIO:
                for k in K_LIST:
                    if k >= s:
                        continue
                    t0 = time.time()
                    for r in range(REPS):
                        H = G.copy()
                        if mode == "embedded":
                            group = [int(x) for x in rng.choice(n0, size=s, replace=False)]
                            inner = nx.random_regular_graph(gr, s, seed=int(rng.integers(1 << 30)))
                            H.add_edges_from((group[u], group[v]) for u, v in inner.edges())
                        else:
                            group = list(range(n0, n0 + s))
                            inner = nx.random_regular_graph(D, s, seed=int(rng.integers(1 << 30)))
                            H.add_edges_from((n0 + u, n0 + v) for u, v in inner.edges())
                            for _ in range(gr * s):
                                H.add_edge(int(rng.choice(group)), int(rng.integers(n0)))
                        seeds = [int(x) for x in rng.choice(group, size=k, replace=False)]
                        pos = np.zeros(H.number_of_nodes(), dtype=bool)
                        pos[group] = True
                        cand = np.ones(H.number_of_nodes(), dtype=bool)
                        cand[seeds] = False
                        y = pos[cand]
                        N, m = int(cand.sum()), int(y.sum())
                        for method, sc in scores(H, seeds, rng).items():
                            sc = sc[cand] + rng.random(N) * 1e-12  # random tie-breaking
                            order = np.argsort(-sc)
                            h10, h50 = int(y[order[:10]].sum()), int(y[order[:50]].sum())
                            rk = rankdata(sc)
                            auc = (rk[y].sum() - m * (m + 1) / 2) / (m * (N - m))
                            wr.writerow(
                                {
                                    "s": s,
                                    "g_per_member": gr,
                                    "k": k,
                                    "rep": r,
                                    "method": method,
                                    "p10": h10 / 10,
                                    "p50": h50 / 50,
                                    "auc": round(auc, 5),
                                    "pval10": hypergeom.sf(h10 - 1, N, m, 10),
                                    "pval50": hypergeom.sf(h50 - 1, N, m, 50),
                                }
                            )
                    print(f"s={s} g/s={gr} k={k}: {time.time() - t0:.0f} s", flush=True)


if __name__ == "__main__":
    main()
