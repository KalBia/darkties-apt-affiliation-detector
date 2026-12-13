"""Fold evaluation runner — evaluation protocol v0 (docs/evaluation_protocol.md §1, §4–9); step 3 of 3.

Reads folds (darkties.evaluation.folds) and method rankings (`<rankings>/<method>/<unit>/<fold_id>.csv`,
`persona,score`), computes the pooled result and the tests. A missing ranking file for any evaluated fold = error
(exit code 2): a method cannot skip hard folds.

METRICS per test persona in its fold. Evaluated population = forum population − seeds − excluded personas.
Ties = expected value over a random order of the tie (McSherry and Najork, ECIR 2008).
  R@k     recall in top-k: probability that the persona is among the first k (protocol §1: R@50 primary outcome,
          decided 2026-12-10; Kloumann, Ugander and Kleinberg, PNAS 2017 — recall on held-out members).
  AUC     share of the other personas of the evaluated population with a lower score (tie = 1/2); other test
          personas counted as negatives (difference of order 1/N).
  R@FPb   recall at a budget of b false alarms: P(fewer than b non-test personas precede the persona) — H3 "matched
          false-positive budgets" [Prediction: definition to agree with E4a]; descriptive only (no test).
AGGREGATION [Prediction, protocol §6]: persona → block (mean over occurrences) → unit (mean over blocks) → overall
(mean over units). Every actor (block) weighs the same within a unit, every unit the same overall.

TESTS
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
  matched      --features F.csv: for each test persona --per-positive [5] negatives from its fold, greedy, Mahalanobis
               distance on log1p features (Stuart 2010; evaluation.metrics.match); statistic = share of matched
               negatives with a lower score (tie 1/2), the same aggregation; permutation within sets; balance
               |SMD| < 0.25, variances 0.5–2 (evaluation.metrics.balance). Matching does not depend on the method.
  paired comparisons: every pair of methods, differences of block values, sign flips on blocks, two-sided, Holm
               within the family (scheme × metric) — as darkties.experiments.e6.analysis.
  confirmatory: per method, scheme loo: {R@k_main (full test when computed, else conditional), matched} + Holm.
STRATA (--graph; protocol §7): block tier, tercile of seed centrality (mean degree percentile of the seeds in the
forum graph: < 1/3, < 2/3, ≥ 2/3 [Prediction]), reachability (path to some seed), direct tie to a seed.
Seed curve (scheme curve): values by number of seed blocks, without a test.

Usage:
    python -I -X utf8 -m darkties.evaluation.runner --folds data/folds --rankings data/rankings --out result.json
        [--methods ppr0.5,degree] [--schemes loo,block,curve,evidence,document] [--k 10,50,200] [--fp 10,50,200]
        [--perm 10000] [--noise 0.2] [--features F.csv --per-positive 5] [--graph forum=graph.csv …]
        [--null-method ppr0.5] [--per-block blocks.csv]
Output: JSON with aggregates (no persona names); --per-block: values per block (actor_id, no content) — local only.
"""

import argparse
import csv
import json
import math
import os
import sys
from collections import Counter, defaultdict

import numpy as np
from scipy.sparse.csgraph import connected_components
from scipy.stats import rankdata

from darkties.common.io import fail
from darkties.common.stats import holm
from darkties.evaluation.metrics import balance, match
from darkties.ranking.baselines import METHODS, fold_seed, rank, read_folds
from darkties.ranking.graph import load_graphs

SEED = 2026
NPERM = 10000
SCHEMES = ["loo", "block", "curve", "evidence", "document"]
WITH_TEST = ("loo", "block", "evidence", "document")


def read_ranking(path):
    if not os.path.exists(path):
        raise FileNotFoundError(path)
    d = {}
    with open(path, encoding="utf-8-sig", newline="") as f:
        r = csv.DictReader(f)
        if not r.fieldnames or "persona" not in r.fieldnames or "score" not in r.fieldnames:
            fail(f"{path}: expected columns persona,score")
        for w in r:
            p = w["persona"]
            if p in d:
                fail(f"{path}: repeated persona")
            try:
                x = float(w["score"])
            except ValueError:
                fail(f"{path}: score is not a number")
            if not math.isfinite(x):
                fail(f"{path}: score infinite or NaN")
            d[p] = x
    return d


def persona_counts(w_E, w_t):
    """Number of personas of the evaluated population (w_E, contains the persona) with a higher and an equal score
    (excluding the persona itself)."""
    return int((w_E > w_t).sum()), int((w_E == w_t).sum()) - 1


def hit(k, above, tie):
    return np.clip(k - above, 0, tie + 1) / (tie + 1)


class Fold:
    """One fold × one method: metric values for EVERY persona of the evaluated population (for the conditional test)
    and for the test personas."""

    def __init__(self, pop, d, ranking, k_list, fp_list):
        seeds, excl = set(d["seed"]), d["excl"]
        E = [p for p in pop if p not in seeds and p not in excl]
        pos = {p: i for i, p in enumerate(E)}
        missing = [p for p, _ in d["test"] if p not in pos]
        if missing:
            raise ValueError(f"test personas outside the evaluated population: {len(missing)}")
        self.n = n = len(E)
        w = np.array([ranking.get(p, -np.inf) for p in E])
        self._rk = ranking
        order = np.argsort(-w, kind="stable")
        s = w[order]
        new = np.ones(n, bool)
        new[1:] = s[1:] != s[:-1]
        gid = np.cumsum(new) - 1
        start = np.flatnonzero(new)
        size = np.diff(np.append(start, n))
        g = np.empty(n, np.int64)
        g[order] = gid
        above, tie = start[g], size[g] - 1
        self.arr = {f"R@{k}": hit(k, above, tie) for k in k_list}
        self.arr["AUC"] = (n - 1 - above - tie + 0.5 * tie) / max(n - 1, 1)
        self.test = [(p, b, pos[p]) for p, b in d["test"]]
        ti = np.array([i for _, _, i in self.test])
        wt = w[ti]
        self.fp = {}
        for b in fp_list:
            v = []
            for j, i in enumerate(ti):
                others = np.delete(wt, j)
                s_neg = above[i] - int((others > w[i]).sum())
                t_neg = tie[i] - int((others == w[i]).sum())
                v.append(float(np.clip(b - s_neg, 0, t_neg + 1) / (t_neg + 1)))
            self.fp[f"R@FP{b}"] = v

    def score(self, p):
        return self._rk.get(p, -np.inf)


def weights(rows):
    n_ub = Counter((r["u"], r["b"]) for r in rows)
    B_u = Counter(u for u, _ in n_ub)
    U = len(B_u)
    return np.array([1.0 / U / B_u[r["u"]] / n_ub[(r["u"], r["b"])] for r in rows])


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


def block_values(rows, m):
    s, n = defaultdict(float), Counter()
    for r in rows:
        s[(r["u"], r["b"])] += r["x"][m]
        n[(r["u"], r["b"])] += 1
    return {k: s[k] / n[k] for k in s}


def describe(rows, metrics):
    w = weights(rows)
    return {m: float(w @ np.array([r["x"][m] for r in rows])) for m in metrics}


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


class Structure:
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


def main(argv=None):
    evaluate(argv)
    return 0


def evaluate(argv=None, provider=None, graphs=None):
    """The whole evaluation; returns the result dictionary. provider(method, unit, fold_id) → {persona: score} replaces
    reading ranking files (the E6 driver computes rankings in memory with the same rank function); graphs — forum
    graphs already loaded."""
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--folds", required=True)
    ap.add_argument("--rankings")
    ap.add_argument("--out")
    ap.add_argument("--quiet", action="store_true")
    ap.add_argument("--methods")
    ap.add_argument("--schemes", default=",".join(SCHEMES))
    ap.add_argument("--k", default="10,50,200")
    ap.add_argument("--k-main", type=int, default=50)
    ap.add_argument("--fp", default="10,50,200")
    ap.add_argument("--perm", type=int, default=NPERM)
    ap.add_argument("--noise", default="0.2")
    ap.add_argument("--features")
    ap.add_argument("--per-positive", type=int, default=5)
    ap.add_argument("--graph", action="append", default=[])
    ap.add_argument("--null-method")
    ap.add_argument("--per-block")
    a = ap.parse_args(argv)
    k_list = [int(x) for x in a.k.split(",") if x]
    fp_list = [int(x) for x in a.fp.split(",") if x]
    if a.k_main not in k_list:
        fail("--k-main must be in the --k list")
    noises = [float(x) for x in a.noise.split(",") if x]
    schemes = [s for s in a.schemes.split(",") if s]
    if set(schemes) - set(SCHEMES):
        fail(f"unknown schemes {sorted(set(schemes) - set(SCHEMES))}")
    metrics = [f"R@{k}" for k in k_list] + ["AUC"]
    main_m = f"R@{a.k_main}"
    man = json.load(open(os.path.join(a.folds, "manifest.json"), encoding="utf-8"))
    units = sorted(man["units"])
    if provider is None and not a.rankings:
        fail("--rankings required (directory with method rankings)")
    if a.methods:
        methods = [m for m in a.methods.split(",") if m]
    elif provider is not None:
        fail("--methods required with in-memory rankings")
    else:
        methods = (
            sorted(d for d in os.listdir(a.rankings) if os.path.isdir(os.path.join(a.rankings, d)))
            if os.path.isdir(a.rankings)
            else []
        )
    result = {
        "parameters": {k: v for k, v in vars(a).items()},
        "folds_manifest": man.get("parameters"),
        "units": len(units),
        "rejected_units": len(man.get("rejected", [])),
        "methods": {},
    }
    if not units or not methods:
        result["note"] = "no units meet the protocol's conditions" if not units else "no methods"
        if a.out:
            json.dump(result, open(a.out, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
        if not a.quiet:
            print(result["note"])
        return result
    if a.null_method and a.null_method not in methods:
        fail("--null-method must be one of the evaluated methods (observed value from its files)")
    if a.null_method and a.null_method not in METHODS:
        fail(f"--null-method: built-in methods only {METHODS}")
    graphs = graphs if graphs is not None else load_graphs(a.graph)
    struct = {f: Structure(G) for f, G in graphs.items()}
    pop, folds, meta = {}, {}, {}
    for u in units:
        d = os.path.join(a.folds, u)
        pop[u] = [w["persona"] for w in csv.DictReader(open(os.path.join(d, "population.csv"), encoding="utf-8"))]
        folds[u] = read_folds(os.path.join(d, "folds.csv"), set(schemes))
        meta[u] = {}
        for w in csv.DictReader(open(os.path.join(d, "blocks.csv"), encoding="utf-8")):
            meta[u][w["block"]] = {"tier": w["tier"], "actors": w["actors"], "evidence": w["evidence"]}
    strata = {}  # (u, f, persona) → strata (independent of the method)
    for u in units:
        f_ = man["units"][u]["forum"]
        for fid, d in folds[u].items():
            for p, b in d["test"]:
                ws = {"tier": meta[u][b]["tier"]}
                if f_ in struct:
                    ws.update(struct[f_].strata(d["seed"], p))
                strata[(u, fid, p)] = ws

    features = None
    if a.features:
        features = {}
        with open(a.features, encoding="utf-8-sig", newline="") as fh:
            r = csv.DictReader(fh)
            cols = [k for k in r.fieldnames if k != "persona"]
            for w in r:
                v = [float(w[k]) for k in cols]
                if any(x < 0 or not math.isfinite(x) for x in v):
                    fail(f"{a.features}: features must be finite and >= 0")
                features[w["persona"]] = v
    msets, bal = {}, {}
    if features is not None:
        for s in schemes:
            if s not in WITH_TEST:
                continue
            zs, Xp, Xd, pool = [], [], [], {}
            for u in units:
                for fid, d in sorted(folds[u].items()):
                    if d["scheme"] != s:
                        continue
                    zi, test = set(d["seed"]), {p for p, _ in d["test"]}
                    E = [p for p in pop[u] if p not in zi and p not in d["excl"] and p in features]
                    X = np.log1p(np.array([features[p] for p in E])) if E else np.zeros((0, len(cols)))
                    lp = [i for i, p in enumerate(E) if p in test]
                    ln = [i for i, p in enumerate(E) if p not in test]
                    if not lp or len(ln) < a.per_positive:
                        continue
                    rng = np.random.default_rng(fold_seed(u, fid, SEED + 3))
                    for i, chosen in match(X, lp, ln, a.per_positive, rng):
                        zs.append((u, fid, E[i], [E[j] for j in chosen]))
                        Xp.append(X[i])
                        Xd.extend(X[j] for j in chosen)
                    for j in ln:
                        pool[E[j]] = X[j]
            msets[s] = zs
            if zs:
                Xall = np.vstack([np.array(Xp), np.array(list(pool.values())), np.array(Xd)])
                npz, npl = len(Xp), len(pool)
                sets_ = [
                    (i, np.arange(npz + npl + i * a.per_positive, npz + npl + (i + 1) * a.per_positive))
                    for i in range(npz)
                ]
                bal[s] = balance(Xall, list(range(npz)), list(range(npz, npz + npl)), sets_, cols)

    all_blocks = defaultdict(dict)  # (scheme, metric) → {method: {(u, b): v}}
    per_block = []
    for m in methods:
        wm = {"schemes": {}}
        rows_s, flds = defaultdict(list), {}
        missing = []
        for u in units:
            for fid, d in sorted(folds[u].items()):
                sc = os.path.join(a.rankings or "", m, u, f"{fid}.csv")
                try:
                    rk = provider(m, u, fid) if provider is not None else read_ranking(sc)
                except FileNotFoundError:
                    missing.append(sc)
                    continue
                try:
                    P = Fold(pop[u], d, rk, k_list, fp_list)
                except ValueError as e:
                    fail(f"{u}/{fid}: {e}")
                if d["scheme"] in WITH_TEST:  # curve: test values only, no arrays for permutation
                    flds[(u, fid)] = P
                for j, (p, b, i) in enumerate(P.test):
                    x = {mm: float(P.arr[mm][i]) for mm in metrics}
                    x.update({fpn: v[j] for fpn, v in P.fp.items()})
                    rows_s[d["scheme"]].append(
                        {"u": u, "f": fid, "b": b, "p": p, "x": x, "s": d["seed_blocks"], "w": strata[(u, fid, p)]}
                    )
        if missing:
            fail(f"method {m}: {len(missing)} ranking files missing, e.g. {missing[0]}")
        for s in schemes:
            ws = rows_s.get(s, [])
            if not ws:
                continue
            mx = metrics + [f"R@FP{b}" for b in fp_list]
            ent = {
                "rows": len(ws),
                "blocks": len({(r["u"], r["b"]) for r in ws}),
                "units": len({r["u"] for r in ws}),
                "descriptive": describe(ws, mx),
            }
            if s in WITH_TEST:
                ent["conditional_test"] = conditional_test(ws, flds, metrics, a.perm, SEED)
                ent["worst_case_noise"] = {str(f): evaluation_noise(ws, flds, metrics, f, a.perm, SEED) for f in noises}
                for mm in (main_m, "AUC"):
                    all_blocks[(s, mm)][m] = block_values(ws, mm)
                if s in msets and msets[s]:
                    zs = [z for z in msets[s] if (z[0], z[1]) in flds]
                    pseudo = [
                        {"u": u, "b": next(b for p, b, _ in flds[(u, fid)].test if p == pp)} for u, fid, pp, _ in zs
                    ]
                    w = weights(pseudo)
                    S = np.array(
                        [[flds[(u, fid)].score(pp), *[flds[(u, fid)].score(q) for q in neg]] for u, fid, pp, neg in zs]
                    )
                    c = S.shape[1] - 1
                    F = (
                        (S[:, :, None] > S[:, None, :]).sum(2) + 0.5 * ((S[:, :, None] == S[:, None, :]).sum(2) - 1)
                    ) / c
                    obs = float(w @ F[:, 0])
                    rng = np.random.default_rng(SEED + 1)
                    pr = F[np.arange(len(zs)), rng.integers(0, c + 1, size=(a.perm, len(zs)))] @ w
                    ent["matched"] = {
                        "sets": len(zs),
                        "negatives_per_positive": c,
                        "value": obs,
                        "p_perm": (1 + int((pr >= obs - 1e-12).sum())) / (a.perm + 1),
                        "random_mean": float(pr.mean()),
                        "balance": bal[s],
                        "balance_within_thresholds": all(v["within_thresholds"] for v in bal[s].values()),
                    }
                st = {}
                for key in sorted({k for r in ws for k in r["w"]}):
                    for v in sorted({r["w"].get(key) for r in ws} - {None}):
                        sub = [r for r in ws if r["w"].get(key) == v]
                        st.setdefault(key, {})[v] = {
                            "rows": len(sub),
                            "blocks": len({(r["u"], r["b"]) for r in sub}),
                            **describe(sub, metrics),
                        }
                ent["strata"] = st
            if s == "curve":
                ent["by_seed_count"] = {
                    str(k): {"rows": len(sub), "units": len({r["u"] for r in sub}), **describe(sub, metrics)}
                    for k in sorted({r["s"] for r in ws})
                    for sub in [[r for r in ws if r["s"] == k]]
                }
            wm["schemes"][s] = ent
            for (u, b), v in sorted(block_values(ws, main_m).items()):
                vauc = block_values(ws, "AUC")[(u, b)]
                per_block.append(
                    {
                        "method": m,
                        "scheme": s,
                        "unit": u,
                        "block": b,
                        "actors": meta[u][b]["actors"],
                        main_m: v,
                        "AUC": vauc,
                    }
                )

        if a.null_method == m and "loo" in wm["schemes"]:
            wm["schemes"]["loo"]["full_test"] = full_test(
                a, m, units, man, graphs, pop, folds, provider, rows_s["loo"], metrics, k_list
            )
        if "loo" in wm["schemes"]:
            e = wm["schemes"]["loo"]
            p_main = (
                e.get("full_test", {}).get(main_m, {}).get("p_full", e["conditional_test"][main_m]["p_conditional"])
            )
            fam = {main_m: p_main}
            if "matched" in e:
                fam["matched"] = e["matched"]["p_perm"]
            wm["confirmatory"] = {
                "p": fam,
                "p_holm": dict(zip(fam, holm(list(fam.values())), strict=True)),
                "test_for_" + main_m: "full" if "full_test" in e else "conditional",
            }
        result["methods"][m] = wm
    result["comparisons"] = {f"{s}|{mm}": comparisons(v, a.perm, SEED + 2) for (s, mm), v in sorted(all_blocks.items())}
    if a.out:
        with open(a.out, "w", encoding="utf-8") as fh:
            json.dump(result, fh, ensure_ascii=False, indent=1)
    if a.per_block:
        with open(a.per_block, "w", encoding="utf-8", newline="") as fh:
            w = csv.DictWriter(
                fh, fieldnames=["method", "scheme", "unit", "block", "actors", main_m, "AUC"], lineterminator="\n"
            )
            w.writeheader()
            w.writerows(per_block)
    result["per_block"] = per_block
    if a.quiet:
        return result
    print(f"units {len(units)}, methods {len(methods)}")
    for m in methods:
        for s, e in result["methods"][m]["schemes"].items():
            t = e.get("conditional_test", {})
            pg = f"p {t[main_m]['p_conditional']:.3g}" if t else ""
            pp = e.get("full_test", {}).get(main_m, {}).get("p_full")
            print(
                f"  {m:<12}{s:<10}blocks {e['blocks']:>3}  "
                + "  ".join(f"{k} {e['descriptive'][k]:.3f}" for k in metrics)
                + f"  {pg}"
                + (f"  p_full {pp:.3g}" if pp is not None else "")
            )
    return result


def full_test(a, m, units, man, graphs, pop, folds, provider, loo_rows, metrics, k_list):
    """Full permutation test on null sets (method m in memory) + consistency check against the files."""
    u0 = units[0]
    f0 = sorted(f for f, d in folds[u0].items() if d["scheme"] == "loo")[0]
    G = graphs.get(man["units"][u0]["forum"])
    if G is None:
        fail("--null-method requires --graph for the units' forums")
    d0 = folds[u0][f0]
    r_mem = rank(G, m, [G.idx[p] for p in d0["seed"] if p in G.idx], fold_seed(u0, f0))
    r_file = provider(m, u0, f0) if provider is not None else read_ranking(os.path.join(a.rankings, m, u0, f"{f0}.csv"))
    mem = {p: float(x) for p, x in zip(G.nodes, r_mem, strict=True) if not np.isnan(x)}
    if set(mem) != set(r_file) or any(abs(mem[p] - r_file[p]) > 1e-9 * max(1.0, abs(mem[p])) for p in mem):
        fail(f"full test: in-memory ranking {m} differs from file {u0}/{f0} — the files do not come from this method")
    obs = {mm: float(weights(loo_rows) @ np.array([r["x"][mm] for r in loo_rows])) for mm in metrics}
    nul = {}
    for u in units:
        sc = os.path.join(a.folds, u, "folds_null.csv")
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


if __name__ == "__main__":
    sys.exit(main())
