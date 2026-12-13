"""E6 / labels: communication structure of the Conti group - verification of the graph from the literature, rebuild
from the logs, cohesion, pseudonyms from the DOJ indictments. Graph construction method: Manatova, McGrath, Camp, "The
organizational anatomy of cybercrime", J. Cybersecurity 12(1) 2026, tyag014, section "Construction of the social
graph" + the authors' code (functions.py, commit 73222516): aliases merged by the "user match list", messages paired
by users, one-sided conversations and "glitch" (echo to the sender) removed, undirected graph, weight = number of
conversation units (dynamic threshold τ: τmin = 30 min, τmax = 12 h, 90th percentile of gaps; <= 4 gaps -> τmin).

Usage:
    python -I -X utf8 -m darkties.graphs.conti_graph data/conti/raw data/seeds/seeds_v0.csv data/conti

Output: <out>/conti_edges.csv (u, v, weight - from the authors' graph), <out>/conti_structure.txt (report).
Safety: message content is used only for comparisons (glitch, "encrypted") - never printed.
"""

import csv
import json
import os
import sys
from collections import defaultdict
from datetime import datetime

import networkx as nx
import numpy as np

TABLE1 = {
    "nodes": 301,
    "edges": 1456,
    "avg_degree": 9.67,
    "max_degree": 145,
    "min_degree": 1,
    "avg_w_degree": 126.50,
    "max_w_degree": 4227,
    "min_w_degree": 1,
    "total_weight": 19039,
    "components": 1,
    "avg_shortest_path": 2.56,
    "density": 0.03,
    "diameter": 44,
    "avg_clustering": 0.43,
}
PAPER_STAGES = {"pair_histories": 2426, "two_sided": 1490, "after_glitch": 1456, "users": 301, "units": 19039}
ENCRYPTED = "[Ошибка: сообщение зашифровано, и невозможно его расшифровать.]"
TAU_MIN, TAU_MAX, P = 30 * 60, 12 * 3600, 90


def log(f, *a):
    s = " ".join(str(x) for x in a)
    print(s, flush=True)
    f.write(s + "\n")


def authors_graph(raw, f):
    sc = os.path.join(raw, "graph_clusters.graphml")
    text = open(sc, encoding="utf-8").read()
    assert "<!ENTITY" not in text and "<!DOCTYPE" not in text, "graphml with entity declarations - not parsed"
    G = nx.read_graphml(sc)
    G = nx.Graph(G)
    deg = [d for _, d in G.degree()]
    wdeg = [d for _, d in G.degree(weight="weight")]
    lcc = G.subgraph(max(nx.connected_components(G), key=len))
    calc = {
        "nodes": G.number_of_nodes(),
        "edges": G.number_of_edges(),
        "avg_degree": round(np.mean(deg), 2),
        "max_degree": max(deg),
        "min_degree": min(deg),
        "avg_w_degree": round(np.mean(wdeg), 2),
        "max_w_degree": max(wdeg),
        "min_w_degree": min(wdeg),
        "total_weight": int(sum(w for *_, w in G.edges(data="weight"))),
        "components": nx.number_connected_components(G),
        "avg_shortest_path": round(nx.average_shortest_path_length(lcc), 2),
        "density": round(nx.density(G), 3),
        "diameter": nx.diameter(lcc),
        "avg_clustering": round(nx.average_clustering(G), 2),
    }
    log(f, "\n## A. Authors' graph (graph_clusters.graphml) vs Table 1 of the paper")
    log(f, f"{'measure':<20}{'Table 1':>10}{'file':>10}  match")
    for k, v in TABLE1.items():
        tol = 0.011 if isinstance(v, float) else 0
        ok = abs(calc[k] - v) <= tol
        log(f, f"{k:<20}{v:>10}{calc[k]:>10}  {'YES' if ok else 'NO'}")
    log(
        f,
        "graph attributes stored in the file:",
        {k: G.graph.get(k) for k in ("diameter", "avg_shortest_path", "density")},
    )
    return G


def rebuild(raw, f):
    alias = {}
    for e in json.load(open(os.path.join(raw, "user_match_list.json"), encoding="utf-8")):
        if e.get("primary"):
            alias[e["primary"]] = e["primary"]
            for a in e.get("aliases", []):
                alias[a] = e["primary"]
    pairs = defaultdict(list)
    n_msg = 0
    for fn in ("chat_logs.json", "jabber_logs.json"):
        for m in json.load(open(os.path.join(raw, fn), encoding="utf-8")):
            n_msg += 1
            s, r = alias.get(m["from"], m["from"]), alias.get(m["to"], m["to"])
            k = tuple(sorted([s, r]))
            pairs[k].append((datetime.fromisoformat(m["ts"]), s, r, m["body"]))
    for k in pairs:
        pairs[k].sort(key=lambda x: x[0])
    log(f, "\n## B. Rebuild from the raw logs (method of the paper) - comparison of stages")
    log(f, f"messages: {n_msg}; aliases in the map: {len(alias)}")
    two = {k: v for k, v in pairs.items() if len({x[1] for x in v}) > 1}

    def glitch(k, v):
        a, b = k
        if len(v) == 2:
            return v[0][1] == a and v[1][1] == b and v[0][3] == v[1][3]
        if len(v) == 4:
            return (
                v[0][1] == a
                and v[1][1] == a
                and v[2][1] == b
                and v[3][1] == b
                and v[0][3] == v[2][3]
                and v[1][3] == v[3][3]
            )
        return False

    no_glitch = {k: v for k, v in two.items() if not glitch(k, v)}
    no_enc = {k: [x for x in v if x[3] != ENCRYPTED] for k, v in no_glitch.items()}
    no_enc = {k: v for k, v in no_enc.items() if v}
    users = {u for k in no_glitch for u in k}
    units = {}
    for k, v in no_enc.items():
        dt = np.array([(v[i][0] - v[i - 1][0]).total_seconds() for i in range(1, len(v))])
        tau = TAU_MIN if len(dt) <= 4 else min(max(np.percentile(dt, P), TAU_MIN), TAU_MAX)
        units[k] = 1 + int((dt > tau).sum())
    res = {
        "pair_histories": len(pairs),
        "two_sided": len(two),
        "after_glitch": len(no_glitch),
        "users": len(users),
        "units": sum(units.values()),
    }
    for k, v in PAPER_STAGES.items():
        log(f, f"{k:<14} paper {v:>6}  rebuilt {res[k]:>6}  {'YES' if v == res[k] else 'NO'}")
    self_pairs = sum(1 for k in pairs if k[0] == k[1])
    log(
        f,
        f'("self" pairs: {self_pairs}; "encrypted" messages: '
        f"{sum(len(v) for v in no_glitch.values()) - sum(len(v) for v in no_enc.values())})",
    )
    return units


def cohesion(G, f):
    log(f, "\n## C. Cohesion of the group (how many internal ties does a member have? cf. semi-synthetic test)")
    deg = np.array([d for _, d in G.degree()])
    log(
        f,
        f"degree: median {np.median(deg):.0f}, quartiles {np.percentile(deg, 25):.0f}/{np.percentile(deg, 75):.0f}; "
        f"share >=1: {np.mean(deg >= 1):.2f}, >=2: {np.mean(deg >= 2):.2f}, >=4: {np.mean(deg >= 4):.2f}, "
        f">=10: {np.mean(deg >= 10):.2f}",
    )
    core = nx.core_number(G)
    log(
        f,
        "k-cores (k: number of nodes in the k-core):",
        {k: sum(1 for v in core.values() if v >= k) for k in (1, 2, 3, 4, 6, 10, 15, 20)},
    )
    for w in (1, 2, 5, 10, 20):
        H = nx.Graph([(u, v) for u, v, x in G.edges(data="weight") if x >= w])
        if H.number_of_nodes() == 0:
            continue
        lcc = max(nx.connected_components(H), key=len)
        log(
            f,
            f"edges with weight >= {w:>2}: {H.number_of_edges():>5}, nodes {H.number_of_nodes():>3}, "
            f"mean degree {2 * H.number_of_edges() / H.number_of_nodes():.2f}, largest component {len(lcc)}",
        )


def doj(G, seeds_csv, f):
    log(f, "\n## D. Pseudonyms from the DOJ indictments (2023-09-07) in the Conti graph")
    deg, wdeg = dict(G.degree()), dict(G.degree(weight="weight"))
    lower = {n.lower(): n for n in G.nodes()}
    for r in csv.DictReader(open(seeds_csv, encoding="utf-8")):
        if "Conti" not in r["group"]:
            continue
        n = lower.get(r["nick"].lower())
        if n is None:
            log(f, f"{r['nick']:<10} - not in the graph")
        else:
            log(
                f,
                f'{r["nick"]:<10} node "{n}": degree {deg[n]}, weighted degree {wdeg[n]}, '
                f"GMM cluster {G.nodes[n].get('gmm_cluster')}",
            )


def main():
    raw, seeds_csv, out = sys.argv[1:4]
    with open(os.path.join(out, "conti_structure.txt"), "w", encoding="utf-8") as f:
        log(f, "# Conti - communication structure (darkties.graphs.conti_graph)")
        G = authors_graph(raw, f)
        units = rebuild(raw, f)
        agree = sum(1 for (u, v), w in units.items() if G.has_edge(u, v) and G[u][v]["weight"] == w)
        log(f, f"edge weights: rebuild = authors' file for {agree} / {G.number_of_edges()} edges")
        cohesion(G, f)
        doj(G, seeds_csv, f)
    with open(os.path.join(out, "conti_edges.csv"), "w", encoding="utf-8", newline="") as g:
        w = csv.writer(g)
        w.writerow(["u", "v", "weight"])
        for u, v, x in G.edges(data="weight"):
            w.writerow([u, v, x])


if __name__ == "__main__":
    main()
