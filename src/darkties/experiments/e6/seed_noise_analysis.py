"""Analysis of E6 part 2 - seed noise (results of darkties.experiments.e6.seed_noise; report part 2 §4).

Usage:
    python -I -X utf8 -m darkties.experiments.e6.seed_noise_analysis data/conti/e6_noise_analysis.txt \
        data/conti/e6_noise_rutor_random.csv data/conti/e6_noise_antichat_random.csv \
        data/conti/e6_noise_rutor_activity.csv data/conti/e6_noise_antichat_activity.csv

Analyses fixed BEFORE looking at the full results (2026-11-28; C7). "Worst" = the worse of the two noise variants
(rand_to_rand, central_to_hub) in a given condition - approximation of the worst case of DP 4.6.
  S1. Level: mean P@50 of PPR alpha = 0.5 (and of the shortest path) without noise and with noise r = ceil(f·k),
      f in {0.1; 0.2; 0.4}; paired difference vs "none" (the same repetitions); for each condition the worse variant.
  S2. Conclusion "ranking better than random": share of repetitions with hypergeometric p of P@50 < 0.05
      (PPR alpha = 0.5) - without noise and in the worse variant.
  S3. Conclusion "PPR alpha = 0.5 not worse than the shortest path": paired difference in P@50 in each condition with
      noise (r > 0, both variants), permutation test with sign flips (experiments.e6.analysis.perm_test, 20 000),
      Holm; FAMILY = all these comparisons in all files.
  S4. Conclusion "central seeds better than random": P@50 doj_role4 vs rand5 at r = 1 (one wrong seed; f 0.25 vs
      0.2), worse variant - descriptive (different k, unpaired).
"""

import csv
import os
import sys
from collections import defaultdict

import numpy as np

from darkties.common.stats import holm
from darkties.experiments.e6.analysis import SEED, perm_test

PPR, BASE = "ppr_0.5", "shortest_path"


def name(p):
    return os.path.basename(p).replace(".csv", "").replace("e6_noise_", "")


def main():
    out_path, files = sys.argv[1], sys.argv[2:]
    out = open(out_path, "w", encoding="utf-8")

    def log(*x):
        s = " ".join(str(y) for y in x)
        print(s, flush=True)
        out.write(s + "\n")

    rng = np.random.default_rng(SEED)
    tests = []
    for path in files:
        d = defaultdict(dict)  # (vis, seeds, r, variant, method) -> {rep: (p50, pval)}
        for r in csv.DictReader(open(path, encoding="utf-8")):
            pv = float(r["pval50"]) if r["pval50"] not in ("", "nan") else np.nan
            d[(r["visibility"], r["seeds"], int(r["r"]), r["variant"], r["method"])][int(r["rep"])] = (
                float(r["p50"]),
                pv,
            )
        cfgs = sorted({(k[0], k[1]) for k in d}, key=lambda x: (x[1], -float(x[0][1:])))
        log(f"\n### {name(path)}")
        log(
            "S1/S2: P@50 PPR alpha=0.5 [shortest path]; delta = paired difference vs no noise; "
            "significant = share of repetitions with p < 0.05"
        )
        for vis, zi in cfgs:
            b = d[(vis, zi, 0, "none", PPR)]
            bb = d[(vis, zi, 0, "none", BASE)]
            sig0 = np.mean([v[1] < 0.05 for v in b.values()])
            log(
                f"{zi:<10}{vis:<6} none: {np.mean([v[0] for v in b.values()]):.2f} "
                f"[{np.mean([v[0] for v in bb.values()]):.2f}], significant {sig0:.2f}"
            )
            for r in sorted({k[2] for k in d if k[0] == vis and k[1] == zi and k[2] > 0}):
                cols = []
                worst = None
                for w in ("rand_to_rand", "central_to_hub"):
                    x = d.get((vis, zi, r, w, PPR))
                    if not x:
                        continue
                    rep = sorted(set(x) & set(b))
                    mean = np.mean([x[i][0] for i in rep])
                    delta = np.mean([x[i][0] - b[i][0] for i in rep])
                    sig = np.mean([x[i][1] < 0.05 for i in rep])
                    xb = d[(vis, zi, r, w, BASE)]
                    cols.append(
                        f"{w}: {mean:.2f} [{np.mean([v[0] for v in xb.values()]):.2f}] delta {delta:+.2f} sig {sig:.2f}"
                    )
                    if worst is None or mean < worst[0]:
                        worst = (mean, w, sig)
                    dd = [x[i][0] - xb[i][0] for i in sorted(set(x) & set(xb))]
                    tests.append((name(path), vis, zi, r, w, float(np.mean(dd)), perm_test(dd, rng)))
                k = {"rand5": 5, "rand10": 10, "doj_role4": 4, "doj10": 10}.get(zi, 0)
                log(f"   r {r} (f {r / k:.2f}): " + "; ".join(cols) + f"  -> worst {worst[1]} {worst[0]:.2f}")

        log("\nS4: doj_role4 vs rand5 at r = 1 (worse variant), P@50 PPR alpha=0.5")
        for vis in sorted({k[0] for k in d}, key=lambda x: -float(x[1:])):
            res = {}
            for zi in ("doj_role4", "rand5"):
                vals = [
                    np.mean([v[0] for v in d[(vis, zi, 1, w, PPR)].values()])
                    for w in ("rand_to_rand", "central_to_hub")
                    if (vis, zi, 1, w, PPR) in d
                ]
                res[zi] = min(vals) if vals else np.nan
            log(f"{vis:<6} doj_role4 {res['doj_role4']:.2f} vs rand5 {res['rand5']:.2f}")

    adj = holm([t[-1] for t in tests])
    log(f"\n## S3. PPR alpha=0.5 vs shortest path under noise - paired, Holm over {len(tests)} tests")
    for path in files:
        sel = [(t, q) for t, q in zip(tests, adj, strict=True) if t[0] == name(path)]
        better = sum(1 for t, q in sel if q < 0.05 and t[5] > 0)
        worse = sum(1 for t, q in sel if q < 0.05 and t[5] < 0)
        log(
            f"{name(path):<20} better {better}/{len(sel)}, worse {worse}/{len(sel)}, median difference "
            f"{np.median([t[5] for t, _ in sel]):+.3f}"
        )
        for t, q in sel:
            if q < 0.05 and t[5] < 0:
                log(f"   WORSE: {t[1]} {t[2]} r {t[3]} {t[4]}: {t[5]:+.3f}, p_Holm {q:.3g}")
    out.close()


if __name__ == "__main__":
    main()
