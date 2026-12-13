"""Fold evaluation runner — evaluation protocol v0 (docs/evaluation_protocol.md §1, §4–9); step 3 of 3.

Reads folds (darkties.evaluation.folds) and method rankings (`<rankings>/<method>/<unit>/<fold_id>.csv`,
`persona,score`), computes the pooled result and the tests. A missing ranking file for any evaluated fold = error
(exit code 2): a method cannot skip hard folds.

Parts (each module documents its method and sources):
  darkties.evaluation.fold_scores        metrics per test persona in its fold (R@k, AUC, R@FPb) and the aggregation
                                         persona → block → unit → overall
  darkties.evaluation.permutation_tests  conditional test, full test (--null-method), worst-case noise (--noise),
                                         paired comparisons of methods, the confirmatory family with Holm
  darkties.evaluation.matched_negatives  matched negatives (--features, --per-positive)
  darkties.evaluation.strata             strata (--graph; protocol §7) and the seed curve (scheme curve)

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
import os
import sys
from collections import defaultdict

from darkties.common.io import fail
from darkties.evaluation.fold_scores import Fold, block_values, describe
from darkties.evaluation.matched_negatives import matched_sets, matched_test, read_features
from darkties.evaluation.metrics import read_ranking
from darkties.evaluation.permutation_tests import (
    comparisons,
    conditional_test,
    confirmatory,
    evaluation_noise,
    full_test,
)
from darkties.evaluation.strata import persona_strata, seed_curve, strata_summary
from darkties.ranking.baselines import METHODS, read_folds
from darkties.ranking.graph import load_graphs

SEED = 2026
NPERM = 10000
SCHEMES = ["loo", "block", "curve", "evidence", "document"]
WITH_TEST = ("loo", "block", "evidence", "document")


def main(argv=None):
    evaluate(argv)
    return 0


def parse_args(argv):
    """Command line → (arguments, k list, false-alarm budgets, noise fractions, schemes)."""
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
    return a, k_list, fp_list, noises, schemes


def method_names(a, provider):
    """Evaluated methods: --methods, else the subdirectories of --rankings."""
    if provider is None and not a.rankings:
        fail("--rankings required (directory with method rankings)")
    if a.methods:
        return [m for m in a.methods.split(",") if m]
    if provider is not None:
        fail("--methods required with in-memory rankings")
    if not os.path.isdir(a.rankings):
        return []
    return sorted(d for d in os.listdir(a.rankings) if os.path.isdir(os.path.join(a.rankings, d)))


def load_units(folds_dir, units, schemes):
    """Population, folds (of the selected schemes) and block metadata of every unit."""
    pop, folds, meta = {}, {}, {}
    for u in units:
        d = os.path.join(folds_dir, u)
        pop[u] = [w["persona"] for w in csv.DictReader(open(os.path.join(d, "population.csv"), encoding="utf-8"))]
        folds[u] = read_folds(os.path.join(d, "folds.csv"), set(schemes))
        meta[u] = {}
        for w in csv.DictReader(open(os.path.join(d, "blocks.csv"), encoding="utf-8")):
            meta[u][w["block"]] = {"tier": w["tier"], "actors": w["actors"], "evidence": w["evidence"]}
    return pop, folds, meta


def method_rows(m, a, units, pop, folds, provider, strata, k_list, fp_list, metrics):
    """Method m on every fold: rows (one per test persona and fold) by scheme, and the Fold objects of the schemes
    with a test (for the permutation tests). A missing ranking file is an error."""
    rows_s, flds, missing = defaultdict(list), {}, []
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
    return rows_s, flds


def scheme_entry(s, ws, flds, metrics, fp_list, noises, nperm, msets, bal):
    """Result of one method in scheme s: descriptive values and, for schemes with a test, the conditional test,
    worst-case noise, matched negatives and strata."""
    mx = metrics + [f"R@FP{b}" for b in fp_list]
    ent = {
        "rows": len(ws),
        "blocks": len({(r["u"], r["b"]) for r in ws}),
        "units": len({r["u"] for r in ws}),
        "descriptive": describe(ws, mx),
    }
    if s in WITH_TEST:
        ent["conditional_test"] = conditional_test(ws, flds, metrics, nperm, SEED)
        ent["worst_case_noise"] = {str(f): evaluation_noise(ws, flds, metrics, f, nperm, SEED) for f in noises}
        if msets.get(s):
            ent["matched"] = matched_test(msets[s], flds, nperm, bal[s], SEED)
        ent["strata"] = strata_summary(ws, metrics)
    if s == "curve":
        ent["by_seed_count"] = seed_curve(ws, metrics)
    return ent


def block_rows(m, s, ws, meta, main_m):
    """Rows of the --per-block file: the main metric and AUC of every block."""
    auc = block_values(ws, "AUC")
    return [
        {"method": m, "scheme": s, "unit": u, "block": b, "actors": meta[u][b]["actors"], main_m: v, "AUC": auc[(u, b)]}
        for (u, b), v in sorted(block_values(ws, main_m).items())
    ]


def write_outputs(a, result, per_block, main_m):
    """--out (JSON) and --per-block (CSV)."""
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


def print_summary(result, methods, metrics, main_m):
    print(f"units {result['units']}, methods {len(methods)}")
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


def evaluate(argv=None, provider=None, graphs=None):
    """The whole evaluation; returns the result dictionary. provider(method, unit, fold_id) → {persona: score} replaces
    reading ranking files (the E6 driver computes rankings in memory with the same rank function); graphs — forum
    graphs already loaded."""
    a, k_list, fp_list, noises, schemes = parse_args(argv)
    metrics = [f"R@{k}" for k in k_list] + ["AUC"]
    main_m = f"R@{a.k_main}"
    man = json.load(open(os.path.join(a.folds, "manifest.json"), encoding="utf-8"))
    units = sorted(man["units"])
    methods = method_names(a, provider)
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
    pop, folds, meta = load_units(a.folds, units, schemes)
    strata = persona_strata(units, man, folds, meta, graphs)
    msets, bal = {}, {}
    if a.features:
        features, cols = read_features(a.features)
        tested = [s for s in schemes if s in WITH_TEST]
        msets, bal = matched_sets(units, pop, folds, tested, features, cols, a.per_positive, SEED)

    all_blocks = defaultdict(dict)  # (scheme, metric) → {method: {(u, b): v}}
    per_block = []
    for m in methods:
        wm = {"schemes": {}}
        rows_s, flds = method_rows(m, a, units, pop, folds, provider, strata, k_list, fp_list, metrics)
        for s in schemes:
            ws = rows_s.get(s, [])
            if not ws:
                continue
            wm["schemes"][s] = scheme_entry(s, ws, flds, metrics, fp_list, noises, a.perm, msets, bal)
            if s in WITH_TEST:
                for mm in (main_m, "AUC"):
                    all_blocks[(s, mm)][m] = block_values(ws, mm)
            per_block += block_rows(m, s, ws, meta, main_m)
        if a.null_method == m and "loo" in wm["schemes"]:
            wm["schemes"]["loo"]["full_test"] = full_test(
                a.folds, a.rankings, m, units, man, graphs, pop, folds, provider, rows_s["loo"], metrics, k_list
            )
        if "loo" in wm["schemes"]:
            wm["confirmatory"] = confirmatory(wm["schemes"]["loo"], main_m)
        result["methods"][m] = wm
    result["comparisons"] = {f"{s}|{mm}": comparisons(v, a.perm, SEED + 2) for (s, mm), v in sorted(all_blocks.items())}
    write_outputs(a, result, per_block, main_m)
    result["per_block"] = per_block
    if not a.quiet:
        print_summary(result, methods, metrics, main_m)
    return result


if __name__ == "__main__":
    sys.exit(main())
