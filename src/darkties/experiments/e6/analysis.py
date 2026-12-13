"""Analysis of the E6 results (from darkties.experiments.e6.injection): paired comparison of methods, the axis "visible
internal degree", seed quality, repeatability.

Usage:
    python -I -X utf8 -m darkties.experiments.e6.analysis data/conti/e6_analysis.txt \
        data/conti/e6_rutor_v2.csv data/conti/e6_antichat.csv --conti data/conti/conti_edges.csv \
        --repeat data/conti/e6_rutor.csv data/conti/e6_rutor_v2.csv

A. Paired comparison (the same repetitions = the same graph, mapping and seeds): difference in P@50 between PPR and the
   shortest path (baseline DP 4.4.1). Test: permutation test with sign flips of the differences (Fisher randomization
   test; DP 4.2.2 - permutation test; ranx `compare()` - Bassani, ECIR 2022), 20 000 permutations, two-sided. Family =
   all comparisons "PPR vs shortest path" in E6 (2 PPR variants x all configurations x forums), fixed before the
   analysis; Holm correction (FWER; Holm 1979).
B. Common axis: P@10 for 5 random seeds as a function of the mean visible internal degree (2·edges/s) - to compare with
   the synthetic group of the semi-synthetic test (part 1 §5; s = 30, k = 5).
C. Seed quality (when the column seed_deg_mean is present): Spearman correlation of the seed degree in the Conti graph
   with P@50 (1 random seed), separately for each visibility.
D. Repeatability (--repeat A B): whether the common columns of both files are identical.
E. Mechanism (--conti edges): share of members without any visible tie at a given visibility.
"""

import csv
import os
import sys
from collections import defaultdict

import numpy as np
from scipy.stats import spearmanr

from darkties.common.stats import holm

NPERM, SEED = 20000, 2026
PPR_METHODS = ["ppr_0.5", "ppr_0.85_by_degree"]
BASE = "shortest_path"


def read(path):
    return list(csv.DictReader(open(path, encoding="utf-8")))


def perm_test(d, rng):
    d = np.asarray(d, float)
    obs = abs(d.mean())
    signs = rng.choice([-1.0, 1.0], size=(NPERM, len(d)))
    return (1 + int((np.abs((signs * d).mean(axis=1)) >= obs - 1e-15).sum())) / (NPERM + 1)


def main():
    out_path = sys.argv[1]
    repeat = None
    a = sys.argv[2:]
    conti = None
    if "--conti" in a:
        i = a.index("--conti")
        conti = a[i + 1]
        a = a[:i] + a[i + 2 :]
    if "--repeat" in a:
        i = a.index("--repeat")
        repeat = a[i + 1 : i + 3]
        a = a[:i]
    files = a
    rng = np.random.default_rng(SEED)
    out = open(out_path, "w", encoding="utf-8")

    def log(*x):
        s = " ".join(str(y) for y in x)
        print(s, flush=True)
        out.write(s + "\n")

    # A
    tests = []
    for path in files:
        idx = defaultdict(dict)
        for r in read(path):
            idx[(r["scenario"], r["visibility"], r["seeds"])].setdefault(r["method"], {})[int(r["rep"])] = float(
                r["p50"]
            )
        for cfg, m in idx.items():
            for met in PPR_METHODS:
                rep = sorted(set(m[met]) & set(m[BASE]))
                d = [m[met][x] - m[BASE][x] for x in rep]
                tests.append(
                    (
                        os.path.basename(path),
                        *cfg,
                        met,
                        float(np.mean(d)),
                        float(np.mean(np.array(d) > 0)),
                        perm_test(d, rng),
                    )
                )
    adj = holm([t[-1] for t in tests])
    log("## A. PPR vs shortest path - difference in P@50 (paired), permutation test, Holm over", len(tests), "tests")
    for met in PPR_METHODS:
        sel = [(t, q) for t, q in zip(tests, adj, strict=True) if t[4] == met]
        better = sum(1 for t, q in sel if q < 0.05 and t[5] > 0)
        worse = sum(1 for t, q in sel if q < 0.05 and t[5] < 0)
        log(
            f"{met}: significantly better in {better}/{len(sel)}, significantly worse in {worse}/{len(sel)}, "
            f"median difference {np.median([t[5] for t, _ in sel]):+.3f}"
        )
        for t, q in sel:
            if not (q < 0.05 and t[5] > 0):
                log(
                    f"   no advantage: {t[0]} {t[1]} {t[2]} {t[3]}: difference {t[5]:+.3f}, "
                    f"wins {t[6]:.2f}, p_Holm {q:.3g}"
                )

    # B
    log("\n## B. P@10 (5 random seeds) vs mean visible internal degree 2·edges/s")
    log(f"{'file':<20}{'scen':<7}{'vis':<6}{'in.deg':>8}{'PPR/deg P@10':>13}{'PPR0.5 P@10':>13}{'short P@10':>12}")
    for path in files:
        g = defaultdict(list)
        for r in read(path):
            if r["seeds"] == "rand5":
                g[(r["scenario"], r["visibility"], r["method"])].append(r)
        for sc, vis, met in sorted(k for k in g if k[2] == "ppr_0.85_by_degree"):
            rr = g[(sc, vis, met)]
            deg = np.mean([2 * float(x["inner_edges"]) / float(x["s"]) for x in rr])
            p = {
                mm: np.mean([float(x["p10"]) for x in g[(sc, vis, mm)]])
                for mm in ("ppr_0.85_by_degree", "ppr_0.5", BASE)
            }
            log(
                f"{os.path.basename(path):<20}{sc:<7}{vis:<6}{deg:>8.2f}{p['ppr_0.85_by_degree']:>13.3f}"
                f"{p['ppr_0.5']:>13.3f}{p[BASE]:>12.3f}"
            )

    # C
    log('\n## C. Seed quality: Spearman(seed degree in Conti, P@50), 1 random seed, scenario "whole"')
    for path in files:
        rows = [r for r in read(path) if r["scenario"] == "whole" and r["seeds"] == "rand1"]
        if not rows or "seed_deg_mean" not in rows[0]:
            continue
        for met in ["ppr_0.5", "ppr_0.85_by_degree", BASE]:
            for vis in ["q1.0", "q0.5", "q0.2", "q0.1", "w5", "w20"]:
                rr = [r for r in rows if r["method"] == met and r["visibility"] == vis]
                deg = np.array([float(r["seed_deg_mean"]) for r in rr])
                p = np.array([float(r["p50"]) for r in rr])
                rho, pv = spearmanr(deg, p)
                hi = p[deg >= 20].mean() if (deg >= 20).any() else float("nan")
                lo = p[deg <= 3].mean() if (deg <= 3).any() else float("nan")
                log(
                    f"{os.path.basename(path):<20}{met:<24}{vis:<6} rho {rho:+.2f} (p {pv:.2g}); "
                    f"P@50 seed deg >= 20: {hi:.2f} (n {(deg >= 20).sum()}), deg <= 3: {lo:.2f} (n {(deg <= 3).sum()})"
                )

    # D
    if repeat:
        a1, a2 = read(repeat[0]), read(repeat[1])
        common = [k for k in a1[0] if k in a2[0]]
        diff = sum(1 for x, y in zip(a1, a2, strict=False) if any(x[k] != y[k] for k in common))
        names = [os.path.basename(p) for p in repeat]
        if names[0] == names[1]:  # the same file name in two runs: the directories tell them apart
            names = [os.path.normpath(p) for p in repeat]
        log(
            f"\n## D. Repeatability: {names[0]} vs {names[1]}: rows {len(a1)} / {len(a2)}, common columns "
            f"{len(common)}, differing rows: {diff}"
        )
    # E
    if conti:
        edges = [(r["u"], r["v"], int(r["weight"])) for r in csv.DictReader(open(conti, encoding="utf-8"))]
        deg = defaultdict(int)
        for u, v, _ in edges:
            deg[u] += 1
            deg[v] += 1
        d = np.array(list(deg.values()))
        log("\n## E. Mechanism: Conti members without any visible tie (unreachable for graph methods)")
        for q in (1.0, 0.5, 0.2, 0.1):
            log(
                f"q {q}: share isolated (expected, mean (1-q)^degree) {np.mean((1 - q) ** d):.2f}; "
                f"mean degree {q * d.mean():.2f}"
            )
        for w in (5, 20):
            dw = defaultdict(int)
            for u, v, x in edges:
                if x >= w:
                    dw[u] += 1
                    dw[v] += 1
            log(f"weight >= {w}: isolated {1 - len(dw) / len(deg):.2f}; mean degree {sum(dw.values()) / len(deg):.2f}")
        members, r2, iso = sorted(deg), np.random.default_rng(SEED), []
        for _ in range(500):
            s, dd = set(r2.choice(members, 30, replace=False).tolist()), set()
            for u, v, _ in edges:
                if u in s and v in s:
                    dd.update((u, v))
            iso.append(1 - len(dd) / 30)
        log(f"30 random members, full visibility: isolated on average {np.mean(iso):.2f} (500 draws)")
        log("(synthetic group of the semi-synthetic test - d-regular graph: isolated 0)")
    out.close()


if __name__ == "__main__":
    main()
