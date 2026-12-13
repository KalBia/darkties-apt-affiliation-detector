"""Summary of the semi-synthetic injection results (from darkties.experiments.synthetic_injection;
docs/feasibility_tests_2026-11.md §5) + internal check of the random ranking.

Usage:
    python -I -X utf8 -m darkties.experiments.synthetic_injection_summary \
        data/azsecure/synthetic_injection_damagelab.csv [data/azsecure/synthetic_injection_rutor.csv ...]

For every (s, g/s, k, method): mean precision in the top-10 and AUC with a 95% interval (mean ± 1.96·sd/√n) and power =
share of repetitions with p < 0.05 (hypergeometric test for the top-10). Check: the method "random" must have AUC ≈ 0.5
(the interval contains 0.5) and power <= ~0.05 + noise; otherwise prints a WARNING.
"""

import csv
import math
import os
import sys
from collections import defaultdict


def mean_ci(rows, col):
    """Mean of column `col` and the half-width of its 95% interval (1.96·sd/√n)."""
    n = len(rows)
    xs = [float(x[col]) for x in rows]
    m = sum(xs) / n
    sd = math.sqrt(sum((x - m) ** 2 for x in xs) / (n - 1)) if n > 1 else 0
    return m, 1.96 * sd / math.sqrt(n)


def main():
    for path in sys.argv[1:]:
        groups = defaultdict(list)
        for r in csv.DictReader(open(path, encoding="utf-8")):
            groups[(int(r["s"]), int(r["g_per_member"]), int(r["k"]), r["method"])].append(r)
        print(f"\n######## {os.path.basename(path)}")  # file name only: the report must not depend on the data dir
        print("s  g/s  k  method            P@10 (95% CI)        AUC (95% CI)         power P@10  n")
        warnings = []
        for (s, g, k, met), rows in sorted(groups.items()):
            n = len(rows)
            p10, e10 = mean_ci(rows, "p10")
            auc, ea = mean_ci(rows, "auc")
            power = sum(float(x["pval10"]) < 0.05 for x in rows) / n
            print(
                f"{s:<3}{g:<5}{k:<3}{met:<17} {p10:.3f} ±{e10:.3f}      {auc:.3f} ±{ea:.3f}      {power:.2f}       {n}"
            )
            if met == "random" and (abs(auc - 0.5) > max(ea, 0.02) or power > 0.12):
                warnings.append(f"s={s} g/s={g} k={k}: AUC {auc:.3f}, power {power:.2f}")
        print("CHECK of the random ranking:", "OK" if not warnings else "WARNING " + "; ".join(warnings))


if __name__ == "__main__":
    main()
