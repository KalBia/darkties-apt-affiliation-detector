"""Permutation tests of the fold evaluation — evaluation protocol v0 §6, §9, §11 (docs/evaluation_protocol.md); used by
darkties.evaluation.runner. Rows and aggregation: darkties.evaluation.fold_scores.

  conditional  for each fold the test personas are replaced by random ones (without replacement) from the fold's
               evaluated population; the same aggregation; p = (b+1)/(m+1), one-sided (Phipson and Smyth 2010);
               --perm [10 000]. Null hypothesis: given the ranking, test personas are exchangeable with other
               candidates. Does not account for the seeds also being labels — so for cheap methods the full test is
               computed as well [Prediction].
  full         --null-method M: null sets from folds_null.csv (random unlabelled personas with the same block
               structure) go through the whole loo with method M computed in memory (ranking.baselines.rank); the
               observed value from method M's files; consistency check: in-memory ranking = file ranking for the
               first fold.
  noise        --noise f: worst-case noise on the evaluation side (DP 4.1, 4.6) — in each unit ceil(f·B) blocks with
               the best value of the given metric removed, then the conditional test on the rest (protocol §9;
               removing the best positives = minimum for P@k, AP, AUC — tests/test_metrics.py).
  paired comparisons: every pair of methods, differences of block values, sign flips on blocks, two-sided, Holm
               within the family (scheme × metric) — as darkties.experiments.e6.analysis.
  confirmatory: per method, scheme loo: {R@k_main (full test when computed, else conditional), matched} + Holm.
Matched negatives (also a permutation test): darkties.evaluation.matched_negatives.
"""

import math
import os
from collections import Counter, defaultdict

import numpy as np

from darkties.common.io import fail
from darkties.common.stats import holm
from darkties.evaluation.fold_scores import block_values, hit, persona_counts, weights
from darkties.evaluation.metrics import read_ranking
from darkties.ranking.baselines import fold_seed, rank, read_folds


def draw_without_replacement(rng, n, t, P):
    if t > n:
        raise ValueError("more test personas than population")
    d = rng.integers(0, n, size=(P, t))
    if t > 1:
        while True:
            s = np.sort(d, 1)
            bad = (s[:, 1:] == s[:, :-1]).any(1)
            if not bad.any():
                break
            d[bad] = rng.integers(0, n, size=(int(bad.sum()), t))
    return d


def conditional_test(rows, folds, metrics, nperm, seed):
    w = weights(rows)
    X = np.array([[r["x"][m] for m in metrics] for r in rows])
    obs = w @ X
    perm = np.zeros((nperm, len(metrics)))
    rng = np.random.default_rng(seed)
    by = defaultdict(list)
    for j, r in enumerate(rows):
        by[(r["u"], r["f"])].append(j)
    for key in sorted(by):
        idx = by[key]
        P = folds[key]
        drawn = draw_without_replacement(rng, P.n, len(idx), nperm)
        for mi, m in enumerate(metrics):
            perm[:, mi] += P.arr[m][drawn] @ w[idx]
    return {
        m: {
            "value": float(obs[mi]),
            "p_conditional": (1 + int((perm[:, mi] >= obs[mi] - 1e-12).sum())) / (nperm + 1),
            "random_mean": float(perm[:, mi].mean()),
        }
        for mi, m in enumerate(metrics)
    }


def evaluation_noise(rows, folds, metrics, f, nperm, seed):
    out = {}
    for m in metrics:
        bv = block_values(rows, m)
        remove = set()
        for u in sorted({u for u, _ in bv}):
            bl = sorted((b for uu, b in bv if uu == u), key=lambda b: (-bv[(u, b)], b))
            remove |= {(u, b) for b in bl[: math.ceil(f * len(bl) - 1e-9)]}
        rest = [r for r in rows if (r["u"], r["b"]) not in remove]
        entry = {"removed_blocks": len(remove), "blocks_before": len(bv)}
        if rest:
            entry.update(conditional_test(rest, folds, [m], nperm, seed)[m])
        out[m] = entry
    return out


def comparisons(method_blocks, nperm, seed):
    """method_blocks: {method: {(u, b): value}} → list of pairwise comparisons with two-sided p (sign flips) and
    Holm."""
    met = sorted(method_blocks)
    keys = sorted(set.intersection(*(set(v) for v in method_blocks.values()))) if met else []
    if len(met) < 2 or not keys:
        return []
    B_u = Counter(u for u, _ in keys)
    w = np.array([1.0 / len(B_u) / B_u[u] for u, _ in keys])
    rng = np.random.default_rng(seed)
    signs = rng.choice([-1.0, 1.0], size=(nperm, len(keys)))
    out = []
    for i, a in enumerate(met):
        for b in met[i + 1 :]:
            d = np.array([method_blocks[a][k] - method_blocks[b][k] for k in keys])
            obs = float(w @ d)
            pr = (signs * d) @ w
            out.append(
                {
                    "a": a,
                    "b": b,
                    "diff_a_minus_b": obs,
                    "blocks": len(keys),
                    "p_two_sided": (1 + int((np.abs(pr) >= abs(obs) - 1e-12).sum())) / (nperm + 1),
                }
            )
    for o, h in zip(out, holm([o["p_two_sided"] for o in out]), strict=True):
        o["p_holm"] = h
    return out


def confirmatory(e, main_m):
    """Confirmatory family of scheme loo: R@k_main (full test when computed, else conditional) and matched; Holm."""
    p_main = e.get("full_test", {}).get(main_m, {}).get("p_full", e["conditional_test"][main_m]["p_conditional"])
    fam = {main_m: p_main}
    if "matched" in e:
        fam["matched"] = e["matched"]["p_perm"]
    return {
        "p": fam,
        "p_holm": dict(zip(fam, holm(list(fam.values())), strict=True)),
        "test_for_" + main_m: "full" if "full_test" in e else "conditional",
    }


def full_test(folds_dir, rankings_dir, m, units, man, graphs, pop, folds, provider, loo_rows, metrics, k_list):
    """Full permutation test on null sets (method m in memory) + consistency check against the files."""
    u0 = units[0]
    f0 = sorted(f for f, d in folds[u0].items() if d["scheme"] == "loo")[0]
    G = graphs.get(man["units"][u0]["forum"])
    if G is None:
        fail("--null-method requires --graph for the units' forums")
    d0 = folds[u0][f0]
    r_mem = rank(G, m, [G.idx[p] for p in d0["seed"] if p in G.idx], fold_seed(u0, f0))
    r_file = (
        provider(m, u0, f0) if provider is not None else read_ranking(os.path.join(rankings_dir, m, u0, f"{f0}.csv"))
    )
    mem = {p: float(x) for p, x in zip(G.nodes, r_mem, strict=True) if not np.isnan(x)}
    if set(mem) != set(r_file) or any(abs(mem[p] - r_file[p]) > 1e-9 * max(1.0, abs(mem[p])) for p in mem):
        fail(f"full test: in-memory ranking {m} differs from file {u0}/{f0} — the files do not come from this method")
    obs = {mm: float(weights(loo_rows) @ np.array([r["x"][mm] for r in loo_rows])) for mm in metrics}
    nul = {}
    for u in units:
        sc = os.path.join(folds_dir, u, "folds_null.csv")
        if not os.path.exists(sc):
            fail(f"full test: missing {sc} (generator with --schemes …,null)")
        Gu = graphs[man["units"][u]["forum"]]
        index = {p: i for i, p in enumerate(pop[u])}
        gi = np.array([Gu.idx.get(p, -1) for p in pop[u]])
        for fid, d in read_folds(sc).items():
            nul.setdefault(fid.split("_")[0], []).append((u, fid, d, Gu, index, gi))
    dist = {mm: [] for mm in metrics}
    for rep in sorted(nul):
        rows = []
        for u, fid, d, Gu, index, gi in nul[rep]:
            sc_g = rank(Gu, m, [Gu.idx[p] for p in d["seed"] if p in Gu.idx], fold_seed(u, fid))
            sc_g = np.where(np.isnan(sc_g), -np.inf, sc_g)
            w_pop = np.where(gi >= 0, sc_g[np.maximum(gi, 0)], -np.inf)
            mask = np.ones(len(gi), bool)
            mask[[index[p] for p in d["seed"]] + [index[p] for p in d["excl"] if p in index]] = False
            w_E = w_pop[mask]
            n = len(w_E)
            for p, b in d["test"]:
                wt = w_pop[index[p]]
                ab, ti = persona_counts(w_E, wt)
                x = {f"R@{k}": float(hit(k, ab, ti)) for k in k_list}
                x["AUC"] = (n - 1 - ab - ti + 0.5 * ti) / max(n - 1, 1)
                rows.append({"u": u, "b": b, "x": x})
        ww = weights(rows)
        for mm in metrics:
            dist[mm].append(float(ww @ np.array([r["x"][mm] for r in rows])))
    R = len(nul)
    return {
        mm: {
            "value": obs[mm],
            "null_sets": R,
            "p_full": (1 + sum(v >= obs[mm] - 1e-12 for v in dist[mm])) / (R + 1),
            "random_mean": float(np.mean(dist[mm])),
        }
        for mm in metrics
    }
