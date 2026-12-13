"""Summary of E6 through the protocol (darkties.experiments.e6.protocol): per setting (forum x mapping x visibility x
scenario) - how many repetitions give an E2b unit at all (>= 2 labelled actors on the forum), mean result and the
2.5-97.5 percentile interval over repetitions, share of significant repetitions (alpha = 0.05; conditional test of the
runner - this is the "power" of the protocol in this setting), result under noise f = 0.2, reachability of the hidden
personas; comparison of PPR alpha = 0.5 with other methods (difference PPR - method; share of repetitions with
a significant advantage / defeat of PPR, two-sided p without correction - each repetition is a separate experiment).

Usage:
    python -I -X utf8 -m darkties.experiments.e6.protocol_summary data/conti/e6p_summary.txt \
        data/conti/e6p_rutor_random.csv ...
"""

import csv
import sys
from collections import defaultdict

import numpy as np

METHODS = ["ppr0.5", "ppr0.85", "ppr0.85_deg", "common", "shortest", "degree", "random"]
ALPHA = 0.05


def f(x):
    return float(x) if x not in ("", None) else np.nan


def setting_key(w):
    return (w["forum"], w["mapping"], w["scenario"], w["visibility"])


def of_method(ws, m):
    return [w for w in ws if w["method"] == m]


def mean_col(v, c):
    return np.nanmean([f(w[c]) for w in v])


def share_sig(v, c):
    return np.mean([f(w[c]) < ALPHA for w in v])


def ppr_sign(c):
    """+1 when PPR alpha = 0.5 is method a of the comparison, -1 when it is method b."""
    return 1.0 if c["a"] == "ppr0.5" else -1.0


def better_worse(cs, met):
    """Shares of comparisons where PPR alpha = 0.5 is significantly better / worse on the metric met."""
    return (
        np.mean([(f(c["p_" + met]) < ALPHA) and ppr_sign(c) * f(c["diff_" + met]) > 0 for c in cs]),
        np.mean([(f(c["p_" + met]) < ALPHA) and ppr_sign(c) * f(c["diff_" + met]) < 0 for c in cs]),
    )


def summary_table(gr, cmp, key):
    """One line per setting: PPR alpha = 0.5, shortest path (SP), degree (deg)."""
    out = [
        "SUMMARY TABLE - unit: share of repetitions with an E2b unit; bl: blocks (labelled actors) on average;",
        "tie: hidden personas with a direct tie to a seed; sig: share of repetitions with p < 0.05; noise: significant",
        "after the worst noise f = 0.2; PPR-SP bet/wor: share of repetitions with a significant advantage "
        "/ defeat of PPR",
        "(two-sided)",
        f"{'forum':<9}{'mapping':<10}{'scen':<7}{'q':<5}{'unit':>5}{'bl':>5}{'tie':>5} | {'PPR R50':>7}{'sig':>5}"
        f"{'AUC':>6}{'sig':>5}{'noise':>6} | {'SP R50':>7}{'sig':>5} | {'deg AUC':>7}{'sig':>5} | "
        f"PPR-SP R50 bet/wor   AUC bet/wor",
    ]
    for k in sorted(gr, key=lambda k: (k[0] != "rutor", k[1] != "random", k[2] != "whole", -float(k[3][1:]))):
        ws = gr[k]
        reps = {w["rep"] for w in ws}
        with_unit = {w["rep"] for w in ws if w["unit"] == "1"}
        pp, sp, dg = of_method(ws, "ppr0.5"), of_method(ws, "shortest"), of_method(ws, "degree")
        line = f"{k[0]:<9}{k[1]:<10}{k[2]:<7}{k[3]:<5}{len(with_unit) / len(reps):>5.0%}"
        if not pp:
            out.append(line)
            continue
        m, sig = mean_col, share_sig
        cs = [c for c in cmp if key(c) == k and {c["a"], c["b"]} == {"ppr0.5", "shortest"}]
        (a, b), (c2, d) = better_worse(cs, "R@50"), better_worse(cs, "AUC")
        out.append(
            line + f"{m(pp, 'blocks'):>5.1f}{m(pp, 'tie_to_seed'):>5.0%} | {m(pp, 'R@50'):>7.3f}"
            f"{sig(pp, 'p_R@50'):>5.0%}{m(pp, 'AUC'):>6.3f}{sig(pp, 'p_AUC'):>5.0%}{sig(pp, 'noise02_p'):>6.0%} | "
            f"{m(sp, 'R@50'):>7.3f}{sig(sp, 'p_R@50'):>5.0%} | {m(dg, 'AUC'):>7.3f}{sig(dg, 'p_AUC'):>5.0%} | "
            f"{a:>7.0%}/{b:<4.0%}        {c2:>4.0%}/{d:<4.0%}"
        )
    return out


def main():
    out_path, files = sys.argv[1], sys.argv[2:]
    rows, cmp = [], []
    for p in files:
        rows += list(csv.DictReader(open(p, encoding="utf-8")))
        cmp += list(csv.DictReader(open(p.replace(".csv", "_comparisons.csv"), encoding="utf-8")))
    key = setting_key
    gr = defaultdict(list)
    for w in rows:
        gr[key(w)].append(w)
    out = [
        'E6 through evaluation protocol v0 - summary (R@k: recall in the top-k of the hidden actor, "leave one actor',
        'out" on the labelled Conti members; p: conditional test of the runner; "significant" = share of repetitions',
        "with p < 0.05)",
        "",
    ]
    out += summary_table(gr, cmp, key) + [""]
    for k in sorted(gr):
        ws = gr[k]
        reps = {w["rep"] for w in ws}
        with_unit = {w["rep"] for w in ws if w["unit"] == "1"}
        lab = np.mean([f(w["labels_on_forum"]) for w in ws if w["method"] in ("", "ppr0.5")])
        out.append(
            f"== {k[0]} | mapping {k[1]} | {k[2]} | visibility {k[3]}: repetitions {len(reps)}, "
            f"with an E2b unit {len(with_unit)} ({len(with_unit) / len(reps):.0%}); labels on the forum on average "
            f"{lab:.1f}"
        )
        if not with_unit:
            out.append("")
            continue
        bl = np.mean([f(w["blocks"]) for w in ws if w["method"] == "ppr0.5"])
        reach = np.mean([f(w["reachable"]) for w in ws if w["method"] == "ppr0.5"])
        tie = np.mean([f(w["tie_to_seed"]) for w in ws if w["method"] == "ppr0.5"])
        out.append(
            f"   blocks on average {bl:.1f}; hidden personas reachable from the seeds {reach:.0%}, with a direct "
            f"tie to a seed {tie:.0%}"
        )
        out.append(
            f"   {'method':<12}{'R@10':>7}{'R@50':>7}{'[2.5-97.5%]':>15}{'AUC':>7}{'sig. R@50':>14}"
            f"{'sig. AUC':>13}{'R@50 noise':>11}{'sig. noise':>14}"
        )
        for m in METHODS:
            v = [w for w in ws if w["method"] == m]
            if not v:
                continue
            r50 = np.array([f(w["R@50"]) for w in v])
            nz_p = np.array([f(w["noise02_p"]) for w in v])
            out.append(
                f"   {m:<12}{np.mean([f(w['R@10']) for w in v]):>7.3f}{r50.mean():>7.3f}"
                f"{f'[{np.percentile(r50, 2.5):.2f}-{np.percentile(r50, 97.5):.2f}]':>15}"
                f"{np.mean([f(w['AUC']) for w in v]):>7.3f}"
                f"{np.mean([f(w['p_R@50']) < ALPHA for w in v]):>14.0%}"
                f"{np.mean([f(w['p_AUC']) < ALPHA for w in v]):>13.0%}"
                f"{np.nanmean([f(w['noise02_R@50']) for w in v]):>11.3f}"
                f"{np.mean(np.nan_to_num(nz_p, nan=1.0) < ALPHA):>14.0%}"
            )
        pk = [w for w in cmp if key(w) == k]
        if pk:
            out.append(
                "   PPR alpha = 0.5 vs method (difference PPR - method; share of repetitions: PPR significantly "
                "better / worse)"
            )
            for m in METHODS[1:]:
                v = [w for w in pk if m in (w["a"], w["b"])]
                if not v:
                    continue
                for met in ("R@50", "AUC"):
                    d = np.array([(1.0 if w["a"] == "ppr0.5" else -1.0) * f(w[f"diff_{met}"]) for w in v])
                    p = np.array([f(w[f"p_{met}"]) for w in v])
                    out.append(
                        f"     {m:<12}{met:<5} difference {d.mean():+.3f}; "
                        f"better {np.mean((p < ALPHA) & (d > 0)):.0%}, worse {np.mean((p < ALPHA) & (d < 0)):.0%}"
                    )
        out.append("")
    open(out_path, "w", encoding="utf-8").write("\n".join(out) + "\n")
    print("\n".join(out))


if __name__ == "__main__":
    main()
