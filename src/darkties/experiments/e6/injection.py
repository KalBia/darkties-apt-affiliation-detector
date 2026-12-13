"""E6 (Design Proposal 4.6): semi-synthetic injection of the REAL communication structure of a group (Conti) into a
forum graph - extension of the semi-synthetic test with a synthetic group (darkties.experiments.synthetic_injection,
mode "embedded"). Method: docs/feasibility_tests_2026-11.md §6.

Sources: group structure - graph of Manatova, McGrath, Camp (J. Cybersecurity 2026, tyag014), verified and rebuilt by
darkties.graphs.conti_graph; embedding among existing personas (planted partition) and change of the internal density
(p_in) - Kloumann, Ugander, Kleinberg (arXiv:1607.03483); repetitions, AUC - SybilRank (NSDI 2012, §6.1); PPR / degree
- SybilRank §4.3; baselines, precision in the top-k (10, 50, 200), permutation test - DP 4.4.1, 4.2.2.

Usage:
    python -I -X utf8 -m darkties.experiments.e6.injection data/azsecure/graphs/rutor_eve_b.csv \
        data/conti/conti_edges.csv data/seeds/seeds_v0.csv data/seeds/conti_roles_doj.txt data/conti/e6_rutor.csv

conti_roles_doj.txt - hand-made file (in the repository: inputs/): pseudonyms with roles named in the DOJ press release
of 2023-09-07, one per line (seed set "doj_role4").
Choices without a source (marked in the report): mapping of members to random forum personas; levels of visibility of
the relations on the forum (VISIBILITY); the scenario "30 members on the forum".

Robustness variants (sensitivity of the conclusion to two assumptions without a source; report part 2 §3) - optional
arguments 7 and 8; without them the result is identical to before:
    python -I -X utf8 -m darkties.experiments.e6.injection <host> <edges> <seeds> <roles> <out> 100 activity
    python -I -X utf8 -m darkties.experiments.e6.injection <host> <edges> <seeds> <roles> <out> 100 random \
        rp0.5,rp0.2,rp0.1,rm0.5,rm0.2,rm0.1
  argument 7 - mapping of members to forum personas: "random" (default) or "activity": stratified sampling by degree
    quantiles - the member with the i-th largest degree in the Conti graph (of s members) goes to a random persona
    from the i-th quantile bin of the forum degree (group hubs -> active forum personas) [Prediction: direction
    consistent with DP 2.2 - experts as community leaders (Biswas et al.) - but without a measurement for APT].
  argument 8 - list of visibilities; besides q*/w* also rp<q> / rm<q>: visibility depending on the position in the
    group, p_e = min(1, c·w_e), w_e = sqrt(deg_u·deg_v) (rp - ties of central members visible more often) or 1/w_e
    (rm - less often), c chosen by bisection so that the mean p_e = q (the same expected number of ties as q<q>).
    Degree in the full Conti graph as a proxy of the role [Prediction]; GMM clusters from the paper of Manatova et al.
    2026 (graph_clusters.graphml) - only after reading the full text (cluster names unconfirmed except "Managers").
"""

import csv
import sys
import time

import networkx as nx
import numpy as np
from scipy.stats import hypergeom, rankdata

VISIBILITY = ["q1.0", "q0.5", "q0.2", "q0.1", "w5", "w20"]  # q = random edge retention; w = weight threshold
ALPHAS = [0.5, 0.85, 0.95]
REPS = 100  # SybilRank §6.1: 100 repetitions per scenario
SEED = 2026
TOPK = [10, 50, 200]
MAPPINGS = ("random", "activity")


def read_host(path):  # as in darkties.experiments.synthetic_injection
    G = nx.Graph()
    with open(path, encoding="utf-8") as f:
        for r in csv.DictReader(f):
            G.add_edge(r["source"], r["target"])
    G = G.subgraph(max(nx.connected_components(G), key=len)).copy()
    return nx.convert_node_labels_to_integers(G)


def scores(H, seeds, rng):  # as in darkties.experiments.synthetic_injection
    n = H.number_of_nodes()
    res = {}
    pers = {z: 1.0 for z in seeds}
    for a in ALPHAS:
        pr = nx.pagerank(H, alpha=a, personalization=pers, tol=1e-8)
        res[f"ppr_{a}"] = np.array([pr[i] for i in range(n)])
        if a == 0.85:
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


def p_role(edges, deg, mode, q):
    """Visibility probabilities depending on the position of the edge ends, mean = q (bisection over c)."""
    w = np.array([np.sqrt(deg[u] * deg[v]) for u, v, _ in edges], float)
    if mode == "rm":
        w = 1.0 / w
    lo, hi = 0.0, 1.0 / w.min()
    for _ in range(100):
        c = (lo + hi) / 2
        if np.minimum(1.0, c * w).mean() < q:
            lo = c
        else:
            hi = c
    return np.minimum(1.0, (lo + hi) / 2 * w)


def visible(edges, vis, rng, p_vis=None):
    if vis.startswith("q"):
        q = float(vis[1:])
        return [(u, v) for u, v, _ in edges if rng.random() < q]
    if vis[:2] in ("rp", "rm"):
        keep = rng.random(len(edges)) < p_vis[vis]
        return [(u, v) for (u, v, _), z in zip(edges, keep, strict=True) if z]
    threshold = int(vis[1:])
    return [(u, v) for u, v, w in edges if w >= threshold]


def map_members(members, n0, rng, mode, deg_conti, host_order):
    if mode == "random":
        return dict(zip(members, (int(x) for x in rng.choice(n0, size=len(members), replace=False)), strict=True))
    # "activity": the i-th member (descending by degree in Conti, ties at random) -> a random persona from the i-th
    # quantile bin of the forum degree (host_order: personas descending by degree)
    s = len(members)
    tie = rng.random(s)
    order = sorted(range(s), key=lambda i: (-deg_conti[members[i]], tie[i]))
    bounds = np.linspace(0, n0, s + 1).astype(int)
    return {
        members[i]: int(host_order[rng.integers(bounds[j], max(bounds[j + 1], bounds[j] + 1))])
        for j, i in enumerate(order)
    }


def main():
    global REPS, VISIBILITY
    inp, conti_csv, seeds_csv, roles_txt, out = sys.argv[1:6]
    if len(sys.argv) > 6:  # optional number of repetitions (e.g. 2 for a smoke test)
        REPS = int(sys.argv[6])
    mapping = sys.argv[7] if len(sys.argv) > 7 else "random"
    if mapping not in MAPPINGS:
        sys.exit(f"unknown mapping: {mapping}")
    if len(sys.argv) > 8:
        VISIBILITY = sys.argv[8].split(",")
    # pseudonyms with roles named in the DOJ press release of 2023-09-07 - hand-made file from inputs/
    # (one nick per line)
    roles_doj = [x.strip().lower() for x in open(roles_txt, encoding="utf-8") if x.strip()]
    G = read_host(inp)
    n0 = G.number_of_nodes()
    edges = [(r["u"], r["v"], int(r["weight"])) for r in csv.DictReader(open(conti_csv, encoding="utf-8"))]
    members = sorted({u for u, v, _ in edges} | {v for u, v, _ in edges})
    doj = sorted(
        {r["nick"].lower() for r in csv.DictReader(open(seeds_csv, encoding="utf-8")) if "Conti" in r["group"]}
        & set(members)
    )
    print(
        f"host: {n0} nodes, {G.number_of_edges()} edges; Conti: {len(members)} members, {len(edges)} edges; "
        f"DOJ seeds in the graph: {len(doj)} {doj}",
        flush=True,
    )
    rng = np.random.default_rng(SEED)
    scenarios = {
        "whole": {"rand1": 1, "rand5": 5, "rand10": 10, "doj_role4": roles_doj, "doj10": doj},
        "rand30": {"rand1": 1, "rand3": 3, "rand5": 5},
    }
    deg_conti = {}  # degree in the full Conti graph (before limiting visibility) - for the seed quality analysis
    for u, v, _ in edges:
        deg_conti[u] = deg_conti.get(u, 0) + 1
        deg_conti[v] = deg_conti.get(v, 0) + 1
    p_vis = {vis: p_role(edges, deg_conti, vis[:2], float(vis[2:])) for vis in VISIBILITY if vis[:2] in ("rp", "rm")}
    for vis, p in p_vis.items():
        print(f"{vis}: mean p {p.mean():.3f}, min {p.min():.4f}, max {p.max():.3f}", flush=True)
    host_order = None
    if mapping == "activity":  # forum personas descending by degree, ties at random (separate RNG - sequence unchanged)
        r2 = np.random.default_rng(SEED + 1)
        deg_h = np.array([G.degree(i) for i in range(n0)], float)
        host_order = np.lexsort((r2.random(n0), -deg_h))
        print("mapping: activity (forum degree quantiles)", flush=True)
    fields = (
        ["scenario", "visibility", "seeds", "rep", "s", "inner_edges", "seed_deg_mean", "seed_deg_max", "method", "auc"]
        + [f"p{k}" for k in TOPK]
        + [f"pval{k}" for k in TOPK]
    )
    with open(out, "w", encoding="utf-8", newline="") as f:
        wr = csv.DictWriter(f, fieldnames=fields)
        wr.writeheader()
        for sc, sets in scenarios.items():
            for vis in VISIBILITY:
                t0 = time.time()
                for r in range(REPS):
                    group_n = members if sc == "whole" else sorted(rng.choice(members, size=30, replace=False).tolist())
                    zb = set(group_n)
                    ew = [(u, v) for u, v in visible(edges, vis, rng, p_vis) if u in zb and v in zb]
                    mp = map_members(group_n, n0, rng, mapping, deg_conti, host_order)
                    H = G.copy()
                    H.add_edges_from((mp[u], mp[v]) for u, v in ew)
                    group = list(mp.values())
                    for name, z in sets.items():
                        zn = z if isinstance(z, list) else rng.choice(group_n, size=z, replace=False).tolist()
                        seeds = [mp[x] for x in zn]
                        pos = np.zeros(n0, dtype=bool)
                        pos[group] = True
                        cand = np.ones(n0, dtype=bool)
                        cand[seeds] = False
                        y = pos[cand]
                        N, m = int(cand.sum()), int(y.sum())
                        for method, sco in scores(H, seeds, rng).items():
                            sco = sco[cand] + rng.random(N) * 1e-12
                            order = np.argsort(-sco)
                            rk = rankdata(sco)
                            row = {
                                "scenario": sc,
                                "visibility": vis,
                                "seeds": name,
                                "rep": r,
                                "s": len(group),
                                "inner_edges": len(ew),
                                "method": method,
                                "seed_deg_mean": round(float(np.mean([deg_conti[x] for x in zn])), 2),
                                "seed_deg_max": max(deg_conti[x] for x in zn),
                                "auc": round((rk[y].sum() - m * (m + 1) / 2) / (m * (N - m)), 5),
                            }
                            for k in TOPK:
                                h = int(y[order[:k]].sum())
                                row[f"p{k}"] = h / k
                                row[f"pval{k}"] = hypergeom.sf(h - 1, N, m, k)
                            wr.writerow(row)
                f.flush()
                print(f"{sc} {vis}: {time.time() - t0:.0f} s", flush=True)


if __name__ == "__main__":
    main()
