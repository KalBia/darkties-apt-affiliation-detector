"""List of pseudonyms from the Conti leak in the seed file format (as data/seeds/seeds_v0.csv) - for matching with the
forum corpora by W1.1 (darkties.labels.seed_matching).

Usage:
    python -I -X utf8 -m darkties.labels.conti_nicks data/conti/raw data/conti/conti_nicks.csv

Nick sources: nodes of the graph of Manatova et al. 2026 (301) + names and aliases from the "user match list" map
(alias merging - ibid.). Tier: leak = gold for membership (Design Proposal); public date = leak date (2022-02-27).
"""

import csv
import json
import os
import sys

import networkx as nx


def main():
    raw, out = sys.argv[1:3]
    text = open(os.path.join(raw, "graph_clusters.graphml"), encoding="utf-8").read()
    assert "<!ENTITY" not in text and "<!DOCTYPE" not in text
    G = nx.read_graphml(os.path.join(raw, "graph_clusters.graphml"))
    nicks = {n: n for n in G.nodes()}
    for e in json.load(open(os.path.join(raw, "user_match_list.json"), encoding="utf-8")):
        for a in [e.get("primary")] + e.get("aliases", []):
            if a:
                nicks.setdefault(a, e.get("primary"))
    with open(out, "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(["nick", "group", "group_type", "level", "tier", "source", "public_date"])
        for n, p in sorted(nicks.items()):
            w.writerow(
                [
                    n,
                    f"Conti (leak; {'in the graph' if n in G else 'alias ' + str(p)})",
                    "financial",
                    "L3",
                    "gold",
                    "Conti leak 2022 (graph of Manatova et al. 2026)",
                    "2022-02-27",
                ]
            )
    print(f"nicks: {len(nicks)} (in the graph: {sum(1 for n in nicks if n in G)})")


if __name__ == "__main__":
    main()
