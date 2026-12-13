"""E6 - robustness variants (report part 2 §3): do the E6 conclusions survive a change of two assumptions without
a source?

Input: files from darkties.experiments.e6.injection - the base (random mapping, visibility q*/w*) and the variants:
"activity" (mapping by degree quantiles) and "role" (visibility rp*/rm* depending on the position in the group).

Usage:
    python -I -X utf8 -m darkties.experiments.e6.robustness data/conti/e6_robustness.txt \
        --base data/conti/e6_rutor_v2.csv data/conti/e6_antichat_v2.csv \
        --variants data/conti/e6_rutor_activity.csv data/conti/e6_antichat_activity.csv \
        data/conti/e6_rutor_role.csv data/conti/e6_antichat_role.csv

Analyses (fixed BEFORE looking at the variant results, 2026-11-28):
  W1. Level: mean P@50 (and P@10) of the methods ppr_0.5, ppr_0.85_by_degree, shortest_path, degree for the seeds
      rand5, doj_role4, doj10 (scenario "whole") and rand5 ("rand30"): variant vs base at the same expected visibility
      (rp/rm q <-> base q; activity vis <-> base vis).
  W2. Paired comparison PPR vs shortest path (E6 conclusion, part 1 §6: "PPR alpha = 0.5 never worse, 0/96") - in each
      variant file separately, difference in P@50 in the same repetitions, permutation test with sign flips (20 000)
      and Holm;
      FAMILY = all comparisons "ppr_0.5 or ppr_0.85_by_degree vs shortest_path" in all variant files (as
      darkties.experiments.e6.analysis A, but a separate family - a different conclusion: robustness).
  W3. Degree artefact (part 1 §5, "A lesson first"): in how many configurations the mean P@50 of the baseline
      "degree" >= ppr_0.5.
  W4. Seed quality: Spearman(seed degree in Conti, P@50) for 1 random seed, scenario "whole", ppr_0.5.
"""

import csv
import os
import sys
from collections import defaultdict

import numpy as np
from scipy.stats import spearmanr

from darkties.common.stats import holm
from darkties.experiments.e6.analysis import SEED, perm_test

METHODS = ["ppr_0.5", "ppr_0.85_by_degree", "shortest_path", "degree"]
SEED_SETS = [("whole", "rand5"), ("whole", "doj_role4"), ("whole", "doj10"), ("rand30", "rand5")]


def read(path):
    with open(path, encoding="utf-8") as f:
        return list(csv.DictReader(f))


def name(p):
    return os.path.basename(p).replace(".csv", "")


def forum(p):
    return name(p).split("_")[1]


def counterpart(vis):
    return "q" + vis[2:] if vis[:2] in ("rp", "rm") else vis


def means(rows):
    g = defaultdict(list)
    for r in rows:
        g[(r["scenario"], r["visibility"], r["seeds"], r["method"])].append((float(r["p50"]), float(r["p10"])))
    return {k: (np.mean([a for a, _ in v]), np.mean([b for _, b in v]), len(v)) for k, v in g.items()}


def main():
    out_path = sys.argv[1]
    a = sys.argv[2:]
    base = a[a.index("--base") + 1 : a.index("--variants")]
    variants = a[a.index("--variants") + 1 :]
    out = open(out_path, "w", encoding="utf-8")

    def log(*x):
        s = " ".join(str(y) for y in x)
        print(s, flush=True)
        out.write(s + "\n")

    base_means = {forum(p): means(read(p)) for p in base}
    rng = np.random.default_rng(SEED)
    tests, art = [], []
    log("## W1. P@50 (P@10) - variant vs base at the same expected visibility")
    for p in variants:
        rows = read(p)
        mv, b = means(rows), base_means[forum(p)]
        log(f"\n### {name(p)}  (base: {forum(p)} v2)")
        log(f"{'scen':<6}{'seeds':<10}{'vis':<7}" + "".join(f"{m[:12]:>26}" for m in METHODS))
        for sc, zi in SEED_SETS:
            for vis in sorted({k[1] for k in mv if k[0] == sc and k[2] == zi}):
                cols = []
                for m in METHODS:
                    v, bb = mv.get((sc, vis, zi, m)), b.get((sc, counterpart(vis), zi, m))
                    cols.append(f"{v[0]:.2f} ({v[1]:.2f}) / base {bb[0]:.2f}" if v and bb else "-")
                log(f"{sc:<6}{zi:<10}{vis:<7}" + "".join(f"{x:>26}" for x in cols))
                v, s = mv.get((sc, vis, zi, "ppr_0.5")), mv.get((sc, vis, zi, "degree"))
                if v and s:
                    art.append((name(p), sc, vis, zi, s[0] >= v[0], s[0], v[0]))
        # W2 - paired comparison
        idx = defaultdict(dict)
        for r in rows:
            idx[(r["scenario"], r["visibility"], r["seeds"])].setdefault(r["method"], {})[int(r["rep"])] = float(
                r["p50"]
            )
        for cfg, m in idx.items():
            for met in ("ppr_0.5", "ppr_0.85_by_degree"):
                rep = sorted(set(m[met]) & set(m["shortest_path"]))
                d = [m[met][x] - m["shortest_path"][x] for x in rep]
                tests.append((name(p), *cfg, met, float(np.mean(d)), perm_test(d, rng)))

    adj = holm([t[-1] for t in tests])
    log(f"\n## W2. PPR vs shortest path - paired difference in P@50, Holm over {len(tests)} tests (family: variants)")
    for met in ("ppr_0.5", "ppr_0.85_by_degree"):
        for p in variants:
            sel = [(t, q) for t, q in zip(tests, adj, strict=True) if t[4] == met and t[0] == name(p)]
            better = sum(1 for t, q in sel if q < 0.05 and t[5] > 0)
            worse = sum(1 for t, q in sel if q < 0.05 and t[5] < 0)
            log(
                f"{met:<24}{name(p):<24} better {better}/{len(sel)}, worse {worse}/{len(sel)}, "
                f"median difference {np.median([t[5] for t, _ in sel]):+.3f}"
            )
            for t, q in sel:
                if q < 0.05 and t[5] < 0:
                    log(f"   WORSE: {t[1]} {t[2]} {t[3]}: difference {t[5]:+.3f}, p_Holm {q:.3g}")

    log('\n## W3. Degree artefact: configurations in which P@50 of "degree" >= ppr_0.5')
    for p in variants:
        sel = [x for x in art if x[0] == name(p)]
        bad = [x for x in sel if x[4]]
        log(f"{name(p):<24} {len(bad)}/{len(sel)}; max P@50 of degree {max(x[5] for x in sel):.2f}")
        for x in bad:
            log(f"   {x[1]} {x[2]} {x[3]}: degree {x[5]:.2f} vs ppr_0.5 {x[6]:.2f}")

    log('\n## W4. Seed quality: Spearman(seed degree in Conti, P@50), 1 random seed, "whole", ppr_0.5')
    for p in base + variants:
        rows = [r for r in read(p) if r["scenario"] == "whole" and r["seeds"] == "rand1" and r["method"] == "ppr_0.5"]
        for vis in sorted({r["visibility"] for r in rows}):
            rr = [r for r in rows if r["visibility"] == vis]
            rho, pv = spearmanr([float(r["seed_deg_mean"]) for r in rr], [float(r["p50"]) for r in rr])
            log(f"{name(p):<24}{vis:<7} rho {rho:+.2f} (p {pv:.2g}, n {len(rr)})")
    out.close()


if __name__ == "__main__":
    main()
