"""What variant (a) of the graph (quotes) adds to variant (b) (reply in a thread started by W) -
Characterizing Eve, DP[18] §4.2. Comparison of the graphs <forum>_eve_b.csv and <forum>_eve_ab.csv
(darkties.graphs.quote_graph). Report: docs/feasibility_tests_2026-12.md §5.

Usage:
    python -I -X utf8 -m darkties.experiments.quote_impact data/azsecure/azsecure.sqlite data/azsecure/graphs \
        data/seeds/persona_matches.csv data/azsecure/quote_impact.txt

For every forum with both graphs: nodes, pairs (undirected), share of authors without an edge, largest connected
component. For personas from persona_matches.csv (verdict credible | possible): degree (number of neighbours) in b and
ab, direct ties and distances (undirected) between personas of the same forum. Only nicks and counts.
"""

import csv
import itertools
import os
import sqlite3
import sys
from collections import defaultdict

import networkx as nx


def read_graph(p):
    G = nx.Graph()
    with open(p, encoding="utf-8") as f:
        for r in csv.DictReader(f):
            if r["source"] != r["target"]:
                G.add_edge(r["source"], r["target"])
    return G


def largest_component(G):
    return max((len(c) for c in nx.connected_components(G)), default=0)


def common_neighbours(G, a, b):
    return len(set(G[a]) & set(G[b])) if (a in G and b in G) else 0


def main():
    db, folder, matches, out_path = sys.argv[1:5]
    con = sqlite3.connect(db)
    personas = defaultdict(list)
    with open(matches, encoding="utf-8") as f:
        for r in csv.DictReader(f):
            if r["verdict"] in ("credible", "possible"):
                forum, nick = r["persona"].split(":", 1)
                personas[forum].append((nick, r["verdict"], r["actor_id"] or r["nick"]))
    out = []
    for forum in sorted({n.rsplit("_eve_", 1)[0] for n in os.listdir(folder) if n.endswith("_eve_ab.csv")}):
        pb, pab = os.path.join(folder, f"{forum}_eve_b.csv"), os.path.join(folder, f"{forum}_eve_ab.csv")
        if not os.path.exists(pb):
            out.append(f"\n===== {forum}: no graph (b) - skipped in the comparison")
            continue
        B, AB = read_graph(pb), read_graph(pab)
        n_aut = con.execute(
            "SELECT COUNT(DISTINCT author) FROM posts WHERE forum=? AND author IS NOT NULL AND author<>''", (forum,)
        ).fetchone()[0]
        out.append(f"\n===== {forum}: authors {n_aut}")
        for name, G in (("b ", B), ("ab", AB)):
            nodes, edges = G.number_of_nodes(), G.number_of_edges()
            out.append(
                f"  {name}: nodes {nodes} (without an edge {100 * (n_aut - nodes) / max(n_aut, 1):.1f}% "
                f"of authors); pairs {edges}; mean degree {2 * edges / max(nodes, 1):.2f}; "
                f"largest component {largest_component(G)}"
            )
        out.append(
            f"  gain (ab vs b): nodes +{AB.number_of_nodes() - B.number_of_nodes()}, "
            f"pairs +{AB.number_of_edges() - B.number_of_edges()} "
            f"(+{100 * (AB.number_of_edges() - B.number_of_edges()) / max(B.number_of_edges(), 1):.1f}%)"
        )
        low = {n.lower(): n for n in AB}
        ps = []
        for nick, verdict, actor in personas.get(forum, []):
            n = low.get(nick.lower())
            deg_b = B.degree(n) if n in B else 0
            deg_ab = AB.degree(n) if n in AB else 0
            out.append(
                f"  persona {nick} ({verdict}, {actor}): neighbours b {deg_b} -> ab {deg_ab}"
                + ("" if n else " [not in the graph]")
            )
            if n:
                ps.append((nick, n))
        for (n1, w1), (n2, w2) in itertools.combinations(ps, 2):
            d = {}
            for name, G in (("b", B), ("ab", AB)):
                try:
                    d[name] = nx.shortest_path_length(G, w1, w2) if (w1 in G and w2 in G) else None
                except nx.NetworkXNoPath:
                    d[name] = None
            out.append(
                f"  pair {n1} – {n2}: distance b {d['b']} -> ab {d['ab']}; "
                f"common neighbours b {common_neighbours(B, w1, w2)} -> ab {common_neighbours(AB, w1, w2)}"
            )
    text = "\n".join(out).lstrip()
    with open(out_path, "w", encoding="utf-8") as f:
        f.write(text + "\n")
    print(text)


if __name__ == "__main__":
    main()
