"""Summary of E6 (from darkties.experiments.e6.injection) + internal check of the random ranking.

Usage:
    python -I -X utf8 -m darkties.experiments.e6.summary data/conti/e6_rutor.csv [data/conti/e6_antichat.csv ...]

For every (scenario, visibility, seeds, method): mean P@10, P@50, P@200 and AUC; 95% interval for P@50
(mean ± 1.96·sd/√n); power = share of repetitions with p < 0.05 (hypergeometric test) for P@10 and P@50; mean number of
visible edges inside the group. Check: the method "random" - AUC within 0.5 ± max(CI, 0.02) and power <= 0.12.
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
            groups[(r["scenario"], r["visibility"], r["seeds"], r["method"])].append(r)
        print(f"\n######## {os.path.basename(path)}")  # file name only: the report must not depend on the data dir
        print(
            f"{'scen':<7}{'vis':<6}{'seeds':<10}{'method':<24}{'P@10':>6}{'P@50 (95% CI)':>17}{'P@200':>7}{'AUC':>7}"
            f"{'pow10':>7}{'pow50':>7}{'edges':>7}{'n':>5}"
        )
        warnings = []
        for (sc, vis, sd_set, met), rows in groups.items():
            n = len(rows)
            p10, _ = mean_ci(rows, "p10")
            p50, e50 = mean_ci(rows, "p50")
            p200, _ = mean_ci(rows, "p200")
            auc, ea = mean_ci(rows, "auc")
            ed, _ = mean_ci(rows, "inner_edges")
            pow10 = sum(float(x["pval10"]) < 0.05 for x in rows) / n
            pow50 = sum(float(x["pval50"]) < 0.05 for x in rows) / n
            print(
                f"{sc:<7}{vis:<6}{sd_set:<10}{met:<24}{p10:>6.3f}{p50:>9.3f} ±{e50:.3f}{p200:>7.3f}{auc:>7.3f}"
                f"{pow10:>7.2f}{pow50:>7.2f}{ed:>7.0f}{n:>5}"
            )
            if met == "random" and (abs(auc - 0.5) > max(ea, 0.02) or pow10 > 0.12 or pow50 > 0.12):
                warnings.append(f"{sc} {vis} {sd_set}: AUC {auc:.3f}, pow10 {pow10:.2f}, pow50 {pow50:.2f}")
        print("CHECK of the random ranking:", "OK" if not warnings else "WARNING " + "; ".join(warnings))


if __name__ == "__main__":
    main()
