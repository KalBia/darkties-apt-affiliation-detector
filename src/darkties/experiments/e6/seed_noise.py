"""E6, part 2 (DP 4.6: label-noise sensitivity) on the INPUT side of the method: some seeds are wrong labels.
Report part 2 §4. The evaluation side (false positives) - darkties.evaluation.metrics --noise.

Setting as in E6 (darkties.experiments.e6.injection, scenario "whole group"): Conti graph injected into the forum graph,
seeds from the group. For the same repetitions (graph, mapping, seeds) the result is computed without noise and with
noise - paired comparison.

Noise model - sources:
  - Huang, Li, Candan, Sapino, "Can you really trust that seed?" (ASONAM 2014; extended version, `[full text]` pp. 1,
    19-21): seed set = true positives + a smaller number of known negatives; noise 0/10/20% of the seeds (Table 3,
    p. 19); evaluation: how high the remaining positives land. Here: f in {0.1; 0.2; 0.4} (0.4 - sensitivity,
    [Prediction]), r = ceil(f·k) wrong seeds (distinct r for a given k computed once).
  - DP 4.1: "the same handle is reused by different people on different forums" -> a wrong seed = a persona outside
    the group.
  - SybilRank (Cao et al., NSDI 2012, `[full text]` pp. 2, 4): many seeds limit the damage of a wrongly chosen seed.
  Variants (choice [Prediction]; the exact worst case over all personas is not computable):
    "rand_to_rand"  - r RANDOM seeds replaced by random personas outside the group (mechanism of DP 4.1);
    "central_to_hub" - r MOST CENTRAL seeds (degree in the Conti graph; robustness analysis W4: centrality carries
                       the result)
                       replaced by random forum HUBS outside the group (top 1% of degree).
  The smoke test (2026-11-28) showed that "central_to_hub" does not always hurt more - PPR mass from a hub is diluted,
  from a random persona it concentrates on its neighbours. Worst case in the analysis = minimum of both variants
  (approximation).
  Removed true members stop being seeds -> they enter the evaluation as positives; all seeds (also the wrong ones)
  are excluded from the evaluation. Metrics: darkties.evaluation.metrics (Layout: ties per McSherry-Najork) -
  P@10/50/200, AP, AUC; hypergeometric p for P@50 when the cut-off does not split a tie.

Usage:
    python -I -X utf8 -m darkties.experiments.e6.seed_noise data/azsecure/graphs/rutor_eve_b.csv \
        data/conti/conti_edges.csv data/seeds/seeds_v0.csv data/seeds/conti_roles_doj.txt \
        data/conti/e6_noise_rutor_random.csv 100 random
    (argument 7: mapping "random" or "activity" - as in darkties.experiments.e6.injection)
"""

import csv
import math
import sys
import time

import numpy as np
from scipy.stats import hypergeom

from darkties.evaluation.metrics import Layout
from darkties.experiments.e6.injection import MAPPINGS, SEED, map_members, visible
from darkties.experiments.synthetic_injection import read_graph, scores

VISIBILITY = ["q1.0", "q0.5", "q0.2"]
NOISE_F = [0.1, 0.2, 0.4]
HUB_FRACTION = 0.01
TOPK = (10, 50, 200)
METHODS = ["ppr_0.5", "ppr_0.85_by_degree", "shortest_path", "degree", "random"]


def metrics(sco, positive):
    u = Layout(sco, TOPK)
    pos = np.flatnonzero(positive)
    z = np.ones(len(pos))
    m = u.metrics(u.group[pos], z, u.idcg(z))
    N, k = len(sco), 50
    pv = float(hypergeom.sf(int(round(m["P@50"] * k)) - 1, N, len(pos), k)) if u.clean_cut[k] else float("nan")
    return m, pv


def main():
    inp, conti_csv, seeds_csv, roles_txt, out = sys.argv[1:6]
    reps = int(sys.argv[6]) if len(sys.argv) > 6 else 100
    mapping = sys.argv[7] if len(sys.argv) > 7 else "random"
    if mapping not in MAPPINGS:
        sys.exit(f"unknown mapping: {mapping}")
    roles_doj = [x.strip().lower() for x in open(roles_txt, encoding="utf-8") if x.strip()]
    G = read_graph(inp)
    n0 = G.number_of_nodes()
    edges = [(r["u"], r["v"], int(r["weight"])) for r in csv.DictReader(open(conti_csv, encoding="utf-8"))]
    members = sorted({u for u, v, _ in edges} | {v for u, v, _ in edges})
    doj = sorted(
        {r["nick"].lower() for r in csv.DictReader(open(seeds_csv, encoding="utf-8")) if "Conti" in r["group"]}
        & set(members)
    )
    deg_conti = {}
    for u, v, _ in edges:
        deg_conti[u] = deg_conti.get(u, 0) + 1
        deg_conti[v] = deg_conti.get(v, 0) + 1
    deg_h = np.array([G.degree(i) for i in range(n0)], float)
    host_order = None
    if mapping == "activity":
        host_order = np.lexsort((np.random.default_rng(SEED + 1).random(n0), -deg_h))
    rng = np.random.default_rng(SEED + 7)  # sequence separate from E6
    seed_sets = {"rand5": 5, "rand10": 10, "doj_role4": roles_doj, "doj10": doj}
    print(f"host {n0} nodes; Conti {len(members)} members; mapping {mapping}; DOJ seeds {len(doj)}", flush=True)
    fields = [
        "visibility",
        "seeds",
        "k",
        "r",
        "f_nominal",
        "variant",
        "rep",
        "method",
        "p10",
        "p50",
        "p200",
        "ap",
        "auc",
        "pval50",
        "wrong_seed_deg_mean",
    ]
    with open(out, "w", encoding="utf-8", newline="") as f:
        wr = csv.DictWriter(f, fieldnames=fields)
        wr.writeheader()
        for vis in VISIBILITY:
            t0 = time.time()
            for p in range(reps):
                ew = visible(edges, vis, rng)
                mp = map_members(members, n0, rng, mapping, deg_conti, host_order)
                H = G.copy()
                H.add_edges_from((mp[u], mp[v]) for u, v in ew)
                is_member = np.zeros(n0, bool)
                is_member[list(mp.values())] = True
                outside = np.flatnonzero(~is_member)
                hubs = outside[np.argsort(-deg_h[outside], kind="stable")[: max(1, int(HUB_FRACTION * n0))]]
                for set_name, z in seed_sets.items():
                    zn = list(z) if isinstance(z, list) else rng.choice(members, size=z, replace=False).tolist()
                    k = len(zn)
                    conditions = [(0, "none")] + [
                        (r, w)
                        for r in sorted({math.ceil(x * k - 1e-9) for x in NOISE_F})
                        for w in ("rand_to_rand", "central_to_hub")
                    ]
                    for r, variant in conditions:
                        if r == 0:
                            removed, repl = [], []
                        elif variant == "rand_to_rand":
                            removed = rng.choice(zn, size=r, replace=False).tolist()
                            repl = [int(x) for x in rng.choice(outside, size=r, replace=False)]
                        else:
                            removed = sorted(zn, key=lambda x: (-deg_conti[x], x))[:r]
                            repl = [int(x) for x in rng.choice(hubs, size=r, replace=False)]
                        seeds = [mp[x] for x in zn if x not in removed] + repl
                        cand = np.ones(n0, bool)
                        cand[seeds] = False
                        positive = is_member[cand]
                        for method, sco in scores(H, seeds, rng).items():
                            if method not in METHODS:
                                continue
                            m, pv = metrics(sco[cand], positive)
                            wr.writerow(
                                {
                                    "visibility": vis,
                                    "seeds": set_name,
                                    "k": k,
                                    "r": r,
                                    "f_nominal": round(r / k, 3),
                                    "variant": variant,
                                    "rep": p,
                                    "method": method,
                                    "p10": round(m["P@10"], 5),
                                    "p50": round(m["P@50"], 5),
                                    "p200": round(m["P@200"], 5),
                                    "ap": round(m["AP"], 5),
                                    "auc": round(m["AUC"], 5),
                                    "pval50": pv,
                                    "wrong_seed_deg_mean": round(float(np.mean(deg_h[repl])), 1) if repl else "",
                                }
                            )
                f.flush()
            print(f"{vis}: {time.time() - t0:.0f} s", flush=True)


if __name__ == "__main__":
    main()
