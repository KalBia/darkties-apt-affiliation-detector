"""E6 through evaluation protocol v0: injection of the Conti structure into a forum graph, then EXACTLY the same path as
E2b - fold generator (darkties.evaluation.folds) and runner (darkties.evaluation.runner), baselines from
darkties.ranking.baselines.

Question: if Conti were on this forum (at a given visibility of relations and mapping of members to personas), would
the E2b protocol - knowing only the members with LABELS (pseudonyms from the label tables of groups of ATT&CK G0102:
Conti + TrickBot, which are nodes of the Conti graph; 19 nodes, 17 actor blocks) - detect the hidden actor? The other
Conti members are in the population as unlabelled personas (as in reality: PU, Jain et al. 2017). Difference from E6
of 2026-11-21: there fixed seeds (4 DOJ roles / random) and evaluation on all members; here "leave one actor out" on
the labels, result R@k with the conditional test, noise and comparison of methods - comparable with E2b.

Injection: functions from darkties.experiments.e6.injection (visible, map_members, p_role; sources there): host = the
main component of the forum reply graph; member -> forum persona (random | activity); relation visible with p = q (q*)
or depending on the position (rp*/rm*). Scenarios: whole (301 members on the forum) and rand30 (30 random members -
assumption without a source, as in E6). Choices without a source are marked in the E6 report.

Usage (one forum x one mapping; result CSV + comparisons file):
    python -I -X utf8 -m darkties.experiments.e6.protocol data/azsecure/graphs/rutor_eve_b.csv rutor \
        data/conti/conti_edges.csv data/seeds/seeds_v0.csv data/seeds/labels_groups.csv \
        data/conti/e6p_rutor_random.csv 30 random [q1.0,q0.5,q0.2] [whole,rand30] [perm 2000] [null 0]
Intermediate files (graph with the injection, folds) in a temporary directory next to the output, removed at the end.
"""

import contextlib
import csv
import io
import os
import shutil
import sys
import tempfile
import time

import networkx as nx
import numpy as np

from darkties.evaluation import folds as PB
from darkties.evaluation import runner as EF
from darkties.experiments.e6.injection import MAPPINGS, SEED, map_members, p_role, visible
from darkties.ranking import baselines as RB
from darkties.ranking.graph import Graph

ATTCK = "G0102"
FIELDS = [
    "forum",
    "mapping",
    "visibility",
    "scenario",
    "rep",
    "members_on_forum",
    "inner_edges",
    "labels_on_forum",
    "unit",
    "blocks",
    "method",
    "R@10",
    "R@50",
    "R@200",
    "AUC",
    "p_R@50",
    "p_AUC",
    "noise02_R@50",
    "noise02_p",
    "reachable",
    "tie_to_seed",
    "p_full_R@50",
]
FIELDS_CMP = ["forum", "mapping", "visibility", "scenario", "rep", "a", "b", "diff_R@50", "p_R@50", "diff_AUC", "p_AUC"]


def main():
    graph_csv, forum, conti_csv, seeds_csv, groups_csv, out = sys.argv[1:7]
    R = int(sys.argv[7])
    mapping = sys.argv[8]
    vis_list = sys.argv[9].split(",") if len(sys.argv) > 9 else ["q1.0", "q0.5", "q0.2"]
    scen = sys.argv[10].split(",") if len(sys.argv) > 10 else ["whole", "rand30"]
    nperm = int(sys.argv[11]) if len(sys.argv) > 11 else 2000
    null = int(sys.argv[12]) if len(sys.argv) > 12 else 0
    if mapping not in MAPPINGS:
        sys.exit(f"unknown mapping {mapping}")
    for sc in scen:
        if sc not in ("whole", "rand30"):
            sys.exit(f"unknown scenario {sc}")
    # host: main component (as read_graph in E6), names kept and sorted (deterministic)
    H0 = nx.Graph()
    for r in csv.DictReader(open(graph_csv, encoding="utf-8")):
        if r["source"] != r["target"]:
            H0.add_edge(r["source"], r["target"])
    H0 = H0.subgraph(max(nx.connected_components(H0), key=len)).copy()
    names = sorted(H0.nodes)
    n0 = len(names)
    edges_h = sorted(tuple(sorted(e)) for e in H0.edges)
    edges = [(r["u"], r["v"], int(r["weight"])) for r in csv.DictReader(open(conti_csv, encoding="utf-8"))]
    members = sorted({u for u, v, _ in edges} | {v for u, v, _ in edges})
    deg_conti = {}
    for u, v, _ in edges:
        deg_conti[u] = deg_conti.get(u, 0) + 1
        deg_conti[v] = deg_conti.get(v, 0) + 1
    gr = {g["group_id"]: g for g in csv.DictReader(open(groups_csv, encoding="utf-8-sig"))}
    labelled = sorted(
        {
            w["nick"].lower()
            for w in csv.DictReader(open(seeds_csv, encoding="utf-8-sig"))
            if gr[w["group_id"]]["attck"] == ATTCK
        }
        & set(members)
    )
    print(
        f"{forum}: host {n0} nodes, {len(edges_h)} edges; Conti {len(members)} members; with a label {len(labelled)}",
        flush=True,
    )
    p_vis = {w: p_role(edges, deg_conti, w[:2], float(w[2:])) for w in vis_list if w[:2] in ("rp", "rm")}
    host_order = None
    if mapping == "activity":
        deg_h = np.array([H0.degree(x) for x in names], float)
        host_order = np.lexsort((np.random.default_rng(SEED + 1).random(n0), -deg_h))
    rng = np.random.default_rng(SEED + 11)
    tmp = tempfile.mkdtemp(prefix="e6p_", dir=os.path.dirname(os.path.abspath(out)))
    try:
        with (
            open(out, "w", encoding="utf-8", newline="") as f,
            open(out.replace(".csv", "_comparisons.csv"), "w", encoding="utf-8", newline="") as fc,
        ):
            wr = csv.DictWriter(f, fieldnames=FIELDS, lineterminator="\n")
            wc = csv.DictWriter(fc, fieldnames=FIELDS_CMP, lineterminator="\n")
            wr.writeheader()
            wc.writeheader()
            for sc in scen:
                for vis in vis_list:
                    t0 = time.time()
                    for r in range(R):
                        group_n = (
                            members if sc == "whole" else sorted(rng.choice(members, size=30, replace=False).tolist())
                        )
                        zb = set(group_n)
                        ew = [(u, v) for u, v in visible(edges, vis, rng, p_vis) if u in zb and v in zb]
                        mp = map_members(group_n, n0, rng, mapping, deg_conti, host_order)
                        with open(f"{tmp}/graph.csv", "w", encoding="utf-8", newline="") as g:
                            w = csv.writer(g, lineterminator="\n")
                            w.writerow(["source", "target"])
                            w.writerows(edges_h)
                            w.writerows((names[mp[u]], names[mp[v]]) for u, v in ew)
                        on_forum = [x for x in labelled if x in zb]
                        with open(f"{tmp}/matches.csv", "w", encoding="utf-8", newline="") as g:
                            w = csv.writer(g, lineterminator="\n")
                            w.writerow(["nick", "persona", "verdict", "actor_id"])
                            w.writerows((x, f"{forum}:{names[mp[x]]}", "credible", "") for x in on_forum)
                        base = {
                            "forum": forum,
                            "mapping": mapping,
                            "visibility": vis,
                            "scenario": sc,
                            "rep": r,
                            "members_on_forum": len(group_n),
                            "inner_edges": len(ew),
                            "labels_on_forum": len(on_forum),
                        }
                        shutil.rmtree(f"{tmp}/p", ignore_errors=True)
                        with contextlib.redirect_stdout(io.StringIO()):
                            PB.main(
                                [
                                    "--labels",
                                    seeds_csv,
                                    "--groups",
                                    groups_csv,
                                    "--matches",
                                    f"{tmp}/matches.csv",
                                    "--population-graph",
                                    f"{forum}={tmp}/graph.csv",
                                    "--out",
                                    f"{tmp}/p",
                                    "--unit",
                                    "attck",
                                    "--schemes",
                                    "loo" + (",null" if null else ""),
                                    "--null",
                                    str(null),
                                ]
                            )
                        u = f"{forum}__{ATTCK}"
                        if not os.path.exists(f"{tmp}/p/{u}/folds.csv"):
                            wr.writerow({**base, "unit": 0, "blocks": 0})
                            continue
                        G = Graph(f"{tmp}/graph.csv", forum)
                        folds = RB.read_folds(f"{tmp}/p/{u}/folds.csv")

                        def provider(m, uu, fid, G=G, folds=folds):
                            z = [G.idx[p] for p in folds[fid]["seed"] if p in G.idx]
                            s = RB.rank(G, m, z, RB.fold_seed(uu, fid))
                            return {p: float(x) for p, x in zip(G.nodes, s, strict=True) if not np.isnan(x)}

                        W = EF.evaluate(
                            [
                                "--folds",
                                f"{tmp}/p",
                                "--methods",
                                ",".join(RB.METHODS),
                                "--schemes",
                                "loo",
                                "--perm",
                                str(nperm),
                                "--noise",
                                "0.2",
                                "--quiet",
                            ]
                            + (["--null-method", "ppr0.5"] if null else []),
                            provider=provider,
                            graphs={forum: G},
                        )
                        for m in RB.METHODS:
                            e = W["methods"][m]["schemes"]["loo"]
                            st = e["strata"]
                            rows = e["rows"]
                            wr.writerow(
                                {
                                    **base,
                                    "unit": 1,
                                    "blocks": e["blocks"],
                                    "method": m,
                                    **{k: round(e["descriptive"][k], 6) for k in ("R@10", "R@50", "R@200", "AUC")},
                                    "p_R@50": e["conditional_test"]["R@50"]["p_conditional"],
                                    "p_AUC": e["conditional_test"]["AUC"]["p_conditional"],
                                    "noise02_R@50": round(
                                        e["worst_case_noise"]["0.2"]["R@50"].get("value", float("nan")), 6
                                    ),
                                    "noise02_p": e["worst_case_noise"]["0.2"]["R@50"].get("p_conditional"),
                                    "reachable": round(st["reachable"].get("yes", {}).get("rows", 0) / rows, 4),
                                    "tie_to_seed": round(st["tie_to_seed"].get("yes", {}).get("rows", 0) / rows, 4),
                                    "p_full_R@50": e.get("full_test", {}).get("R@50", {}).get("p_full"),
                                }
                            )
                        cmp = {}
                        for kl in ("loo|R@50", "loo|AUC"):
                            for o in W["comparisons"].get(kl, []):
                                cmp.setdefault((o["a"], o["b"]), {})[kl] = o
                        for (a_, b_), v in sorted(cmp.items()):
                            if "ppr0.5" not in (a_, b_):
                                continue
                            wc.writerow(
                                {
                                    **{k: base[k] for k in ("forum", "mapping", "visibility", "scenario", "rep")},
                                    "a": a_,
                                    "b": b_,
                                    "diff_R@50": round(v["loo|R@50"]["diff_a_minus_b"], 6),
                                    "p_R@50": v["loo|R@50"]["p_two_sided"],
                                    "diff_AUC": round(v["loo|AUC"]["diff_a_minus_b"], 6),
                                    "p_AUC": v["loo|AUC"]["p_two_sided"],
                                }
                            )
                    f.flush()
                    fc.flush()
                    print(f"  {sc} {vis}: {R} reps, {time.time() - t0:.0f} s", flush=True)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    main()
