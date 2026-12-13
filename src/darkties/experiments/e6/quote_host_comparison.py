"""E6 (injection of the Conti structure) with host eve_b vs eve_ab (graph with quotes) - comparison of P@50 from the
darkties.experiments.e6.summary summaries (docs/feasibility_tests_2026-12.md §5). Prints difference statistics and a
markdown table to standard output.

Usage:
    python -I -X utf8 -m darkties.experiments.e6.quote_host_comparison \
        rutor data/conti/e6_rutor_summary.txt data/conti/e6_rutor_ab_summary.txt \
        antichat data/conti/e6_antichat_summary.txt data/conti/e6_antichat_ab_summary.txt
"""

import re
import sys

ROW = re.compile(r"(\S+)\s+(\S+)\s+(\S+)\s+(\S+)\s+([\d.]+)\s+([\d.]+) ±([\d.]+)\s+([\d.]+)\s+([\d.]+)")
ROWS = [("whole", w, z) for w in ("q1.0", "q0.5", "q0.2", "q0.1") for z in ("rand5", "doj_role4")] + [
    ("rand30", "q1.0", "rand5"),
    ("rand30", "q0.5", "rand5"),
]
METHODS = ("ppr_0.5", "shortest_path", "common_neighbours", "degree")


def read_summary(p):
    """(scenario, visibility, seeds, method) -> (P@50, half-width of the 95% CI)."""
    d = {}
    for line in open(p, encoding="utf-8"):
        m = ROW.match(line)
        if m:
            d[m.group(1, 2, 3, 4)] = (float(m.group(6)), float(m.group(7)))
    if not d:
        raise SystemExit(f"{p}: no rows in the darkties.experiments.e6.summary format")
    return d


def main(argv):
    if len(argv) % 3 or not argv:
        raise SystemExit(__doc__)
    for i in range(0, len(argv), 3):
        forum, b, ab = argv[i], read_summary(argv[i + 1]), read_summary(argv[i + 2])
        common = [k for k in b if k in ab]
        for met in METHODS:
            r = [ab[k][0] - b[k][0] for k in common if k[3] == met]
            beyond = sum(1 for k in common if k[3] == met and abs(ab[k][0] - b[k][0]) > b[k][1] + ab[k][1])
            print(
                f"{forum} {met}: rows {len(r)}, mean difference P@50 (ab-b) {sum(r) / len(r):+.3f}, "
                f"min {min(r):+.3f}, max {max(r):+.3f}, difference larger than the sum of CI half-widths: {beyond}"
            )
        print(f"\n**{forum}** - P@50 ± half-width of the 95% CI, host b -> ab\n")
        print("| Scenario | Visibility | Seeds | " + " | ".join(METHODS) + " |")
        print("|---|---|---|" + "---|" * len(METHODS))
        for s, w, z in ROWS:
            cells = [
                f"{b[k][0]:.3f}±{b[k][1]:.3f} → {ab[k][0]:.3f}±{ab[k][1]:.3f}"
                for k in ((s, w, z, met) for met in METHODS)
            ]
            print(f"| {s} | {w} | {z} | " + " | ".join(cells) + " |")
        print()


if __name__ == "__main__":
    main(sys.argv[1:])
