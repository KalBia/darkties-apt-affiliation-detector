"""Persona ranking evaluation — shared by E2b (main ranking test) and E3, E4a, E4b, E5, E6.
Description and rationale: docs/feasibility_tests_2026-11_part2.md §2; protocol: docs/evaluation_protocol.md §6.

INPUT FORMAT (interface for the team's pipelines)
  ranking     CSV `persona,score` — higher score = persona more likely affiliated. `persona` is any string identifier
              (e.g. `antichat:EoGeneo`), identical to the one in the labels file. No duplicates, finite score. One
              file = one method / one run.
  labels      CSV with a `persona` column (positives). Optional `gain` (relevance for nDCG, > 0; default 1) and any
              columns for stratification (e.g. `tier`).
  seeds       (optional) CSV with a `persona` column: the method's input — excluded from evaluation.
  population  (optional) CSV with a `persona` column: the full candidate population. Personas without a score in the
              ranking go to the end (one shared tie), so a method that scores only part of the graph gains nothing from
              omissions. Without this file the population = ranking personas ∪ positives (positives without a score —
              also at the end).
  features    (optional) CSV `persona,<numbers…>` (e.g. number of posts, tenure in days) for matched negatives.

METRICS (DP 4.2.2: precision in top-10/50/200, PR curves, nDCG, permutation test)
  Ties — every metric is the MEAN over all orderings consistent with the scores (McSherry and Najork, ECIR 2008,
  LNCS 4956, pp. 414–421, `[L-rec][full text]`: P@k p. 417, AP p. 418, nDCG p. 420). Ties are real here: PPR = 0
  outside the seeds' reach, personas without a score at the end.
  P@k   fraction of positives among the first k (McSherry–Najork p. 417). When the cut-off k does not split a tie,
        additionally the exact hypergeometric p-value (as in darkties.experiments.synthetic_injection and
        darkties.experiments.e6.injection).
  AP    average precision (area under the PR curve), McSherry–Najork tie variant p. 418 in closed form per group.
        Without ties = sklearn.metrics.average_precision_score; WITH ties sklearn computes something else (one
        precision for the whole tie group), so it is not the reference here.
  nDCG  discount 1/log2(position+1), gain = value of `gain` (default 1), ties averaged (McSherry–Najork p. 420;
        = sklearn.metrics.ndcg_score(ignore_ties=False), scikit-learn 1.6.1 [DOC]); full and @k.
  AUC   from mid-ranks (Mann–Whitney) — with ties equal to the mean over orderings (a tied pair = 1/2).
  Check in tools tests/test_metrics.py: every metric with ties = mean over a full enumeration of orderings;
  nDCG and AUC (with ties) and AP (without ties) = scikit-learn.

  Permutation test (DP 4.2.2: "repeatedly shuffle the labels"): labels (with gains) randomly assigned to the
  population's personas, NPERM times; p = (1 + #{metric_perm >= metric_obs}) / (NPERM + 1), one-sided (better than
  random). Phipson and Smyth, Stat. Appl. Genet. Mol. Biol. 9(1):39, 2010, `[L-rec][full text]` pp. 6–7: (b+1)/(m+1) is
  the exact p-value for permutations without repetition; with independent draws (here) the exact one is slightly
  smaller (§6), so this value is slightly conservative. The same permutations (same RNG seed) for every file with the
  same population. Null hypothesis: ranking unrelated to labels. "Better than random" is not "better than persona
  activity" — that is what matched negatives are for (below).

  Negatives are UNLABELLED personas, not confirmed negatives: some may be affiliated. AUC and PR curves computed
  against the known labels are then underestimated (Jain, White and Radivojac, AAAI 2017, `[L-rec][full text]`
  pp. 1–2 and 6); the correction requires the share of positives among the unlabelled, which we do not know — report
  uncorrected results as conservative; precision among flagged unlabelled personas is judged in E7.

ADDITIONAL ANALYSES
  --noise f1,f2   worst-case label noise (DP 4.1, 4.6 E6 part 2: "a fixed fraction of the labels is assumed to be
                  incorrect"): ceil(f·m) positives with the HIGHEST scores treated as wrong (→ negatives). For P@k,
                  AP, AUC and binary nDCG this is the minimum over all choices, also with ties (checked by brute force
                  in the test). Note: with AP in the sklearn convention (one precision per tie group) this does not
                  hold — that was the reason to switch to McSherry–Najork AP. With graded gains nDCG under noise is
                  not a guaranteed minimum. The values of f are not given by DP — [Prediction].
  --stratum K     metrics separately for each value of label column K (e.g. tier); positives of other strata are
                  removed from the population (they do not count as negatives).
  --features C    matched negatives (H1: "matched non-affiliated personas"): greedy c:1 matching without replacement,
                  Mahalanobis distance on log1p(features) with the covariance of the negative pool (Stuart,
                  Statistical Science 25(1):1–21, 2010, `[L-rec][full text]` pp. 7–9; log1p — [Prediction]: post counts
                  are skewed, and Mahalanobis works worse with non-normal features, p. 7). c = --per-positive (default
                  5, [Prediction]; more negatives = lower variance, more bias, p. 9). Balance diagnostics
                  (pp. 11–12): SMD before and after, variance ratio, thresholds |SMD| < 0.25 and 0.5–2 (Rubin 2001
                  after Stuart). Statistic: on average, what fraction of matched negatives has a lower score than
                  their positive (tie = 1/2). Test: permutation within sets (which set member is the positive),
                  NPERM times.

Usage:
    python -I -X utf8 -m darkties.evaluation.metrics --labels L.csv --ranking A.csv B.csv --out result.json
        [--seeds S.csv] [--population U.csv] [--k 10,50,200] [--perm 10000] [--noise 0.1,0.2,0.3]
        [--stratum tier] [--features F.csv --per-positive 5] [--pr pr_curve.csv]

Output: JSON (aggregates only, no persona names) + a table on screen. Exit code 2 on an input error.
"""

import argparse
import csv
import json
import math

import numpy as np
from scipy.stats import hypergeom

from darkties.common.io import fail, read_csv

SEED = 2026
K_DEFAULT = (10, 50, 200)  # DP 4.2.2
NPERM_DEFAULT = 10000  # [Prediction]; smallest possible p = 1/(NPERM+1)
PER_POSITIVE = 5  # [Prediction]


class Layout:
    """Population sorted by descending score, with tie groups. Metrics are computed from (group, gain) of the
    positives, so one permutation costs O(m), not O(N)."""

    def __init__(self, score, k_list):
        score = np.asarray(score, float)
        self.N = N = len(score)
        self.k_list = list(k_list)
        order = np.argsort(-score, kind="stable")
        s = score[order]
        new = np.ones(N, bool)
        new[1:] = s[1:] != s[:-1]
        gid = np.cumsum(new) - 1
        self.group = np.empty(N, np.int64)  # tie group of each persona (population index)
        self.group[order] = gid
        start = np.flatnonzero(new)
        size = np.diff(np.append(start, N))
        self.cum_size = np.cumsum(size).astype(float)  # number of personas in groups <= g
        self.mid_rank = N - (2 * start + size - 1) / 2.0  # ascending mid-rank (1 = lowest score)
        # AP with ties (McSherry and Najork 2008, p. 5): positions j = t+1 … t+n of the group; q = j - t - 1.
        # H1 = sum_q 1/(t+1+q),  A = sum_q q/(t+1+q) = n - (t+1)·H1.
        self.t, self.n = start.astype(float), size.astype(float)
        self.H1 = np.add.reduceat(1.0 / np.arange(1, N + 1), start)
        self.A = self.n - (self.t + 1) * self.H1
        self.disc = 1.0 / np.log2(np.arange(2, N + 2))
        self.disc_gr = {}
        for k in self.k_list + [None]:
            d = self.disc.copy()
            if k is not None:
                d[k:] = 0.0
            self.disc_gr[k] = np.add.reduceat(d, start) / size  # mean discount within the group (ties averaged)
        self.frac = {k: np.clip(k - start, 0, size) / size for k in self.k_list}  # share of the group in top-k
        self.clean_cut = {k: k < N and bool(new[k]) for k in self.k_list}

    def idcg(self, gains):
        ideal = np.sort(np.asarray(gains, float))[::-1]
        return {
            k: float((ideal[:n] * self.disc[:n]).sum())
            for k in self.k_list + [None]
            for n in [len(ideal) if k is None else min(k, len(ideal))]
        }

    def ap_terms(self, g, r, R):
        """Contribution of groups g (r positives in the group, R positives in earlier groups) to the sum AP·m —
        McSherry and Najork 2008, p. 5: sum_j (r/n)·(R + (j-t-1)(r-1)/(n-1) + 1)/j, in closed form."""
        r, R, n = np.asarray(r, float), np.asarray(R, float), self.n[g]
        coef = np.divide(r - 1, n - 1, out=np.zeros_like(r), where=n > 1)
        return r / n * ((R + 1) * self.H1[g] + coef * self.A[g])

    def metrics(self, gr, z, idcg):
        """gr: tie groups of the positives; z: their gains (> 0)."""
        m, N = len(gr), self.N
        out = {f"P@{k}": float(self.frac[k][gr].sum() / k) for k in self.k_list}
        g, r = np.unique(gr, return_counts=True)
        out["AP"] = float(self.ap_terms(g, r, np.cumsum(r) - r).sum() / m)
        out["AUC"] = float((self.mid_rank[gr].sum() - m * (m + 1) / 2) / (m * (N - m)))
        for k in self.k_list + [None]:
            out["nDCG" if k is None else f"nDCG@{k}"] = float((z * self.disc_gr[k][gr]).sum() / idcg[k])
        return out


def evaluate(score, gain, k_list=K_DEFAULT, nperm=NPERM_DEFAULT, seed=SEED, curve=False):
    """score: N scores of the population (−inf = no score); gain: N values (0 = negative, > 0 = positive)."""
    score, gain = np.asarray(score, float), np.asarray(gain, float)
    pos = np.flatnonzero(gain > 0)
    m, N = len(pos), len(score)
    if m == 0 or m == N:
        raise ValueError(f"need at least one positive and one negative (N={N}, m={m})")
    u = Layout(score, k_list)
    z = gain[pos]
    idcg = u.idcg(z)
    obs = u.metrics(u.group[pos], z, idcg)
    names = list(obs)
    rng = np.random.default_rng(seed)
    dist = np.empty((nperm, len(names)))
    for b in range(nperm):
        mb = u.metrics(u.group[rng.choice(N, m, replace=False)], z, idcg)
        dist[b] = [mb[n] for n in names]
    res_m = {}
    for j, n in enumerate(names):
        res_m[n] = {
            "value": obs[n],
            "p_perm": (1 + int((dist[:, j] >= obs[n] - 1e-12).sum())) / (nperm + 1),
            "random_mean": float(dist[:, j].mean()),
        }
    for k in k_list:
        if u.clean_cut[k]:
            h = int(round(obs[f"P@{k}"] * k))
            res_m[f"P@{k}"]["p_hypergeom"] = float(hypergeom.sf(h - 1, N, m, k))
    res = {"N": N, "positives": m, "nperm": nperm, "metrics": res_m}
    if curve:
        c = np.bincount(u.group[pos], minlength=len(u.cum_size))
        tp = np.cumsum(c)
        res["pr_curve"] = [
            {"recall": float(tp[g] / m), "precision": float(tp[g] / u.cum_size[g])} for g in np.flatnonzero(c)
        ]
    return res


def worst_case_noise(score, gain, f):
    """ceil(f·m) positives with the highest scores treated as wrong (→ negatives). Returns (new gains, r).
    For P@k, AP, AUC and binary nDCG (all with ties as the mean over orderings) this is the minimum over all choices
    of r positives — checked by brute force in the test (t_noise)."""
    score, gain = np.asarray(score, float), np.asarray(gain, float)
    pos = np.flatnonzero(gain > 0)
    r = math.ceil(f * len(pos) - 1e-9)
    order = pos[np.argsort(-score[pos], kind="stable")]
    z2 = gain.copy()
    z2[order[:r]] = 0.0
    return z2, r


def evaluate_noise(score, gain, f, k_list=K_DEFAULT, nperm=NPERM_DEFAULT, seed=SEED):
    """Metrics under worst-case noise f with the permutation test."""
    z2, r = worst_case_noise(score, gain, f)
    entry = {"flipped_labels": r}
    if (z2 > 0).sum() > 0:
        entry.update(evaluate(score, z2, k_list, nperm, seed)["metrics"])
    return entry


def match(X, pos, neg, c, rng):
    """Greedy c:1 nearest-neighbour matching without replacement, Mahalanobis distance with the covariance matrix of
    the negative pool (Stuart 2010, Statistical Science, pp. 7–9: Mahalanobis works well with < 8 features; for ATT
    the covariance of the control group; greedy matching order random, fixed RNG seed).
    X: features after log1p (row = population persona)."""
    S = np.atleast_2d(np.cov(X[neg], rowvar=False))
    VI = np.linalg.pinv(S)
    avail = np.zeros(len(X), bool)
    avail[neg] = True
    sets = []
    for i in rng.permutation(pos):
        cand = np.flatnonzero(avail)
        if len(cand) < c:
            break
        diff = X[cand] - X[i]
        d = np.einsum("ij,jk,ik->i", diff, VI, diff)
        chosen = cand[np.argsort(d, kind="stable")[:c]]
        avail[chosen] = False
        sets.append((int(i), chosen))
    return sets


def smd(Xp, Y, sd, j):
    """Standardised mean difference of column j between the positives Xp and the group Y (None when sd[j] is 0)."""
    return float((Xp[:, j].mean() - Y[:, j].mean()) / sd[j]) if sd[j] > 0 else None


def balance(X, pos, neg, sets, names):
    """Balance diagnostics (Stuart 2010, pp. 11–12): standardised mean difference (standard deviation of the full
    positive group, the same before and after matching) and variance ratio; thresholds |SMD| < 0.25 and variances
    0.5–2 (Rubin 2001 after Stuart, p. 12). Computed on the matching scale (log1p)."""
    mt = np.concatenate([w for _, w in sets]) if sets else np.array([], int)
    Xp, Xn, Xd = X[pos], X[neg], X[mt]
    sd = Xp.std(0, ddof=1) if len(pos) > 1 else np.full(X.shape[1], np.nan)
    out = {}
    for j, nm in enumerate(names):
        vr = (
            float(Xp[:, j].var(ddof=1) / Xd[:, j].var(ddof=1))
            if len(mt) > 1 and Xd[:, j].var() > 0 and len(pos) > 1
            else None
        )
        out[nm] = {
            "smd_before": smd(Xp, Xn, sd, j),
            "smd_after": smd(Xp, Xd, sd, j) if len(mt) else None,
            "variance_ratio_after": vr,
        }
        out[nm]["within_thresholds"] = (
            out[nm]["smd_after"] is not None and abs(out[nm]["smd_after"]) < 0.25 and vr is not None and 0.5 <= vr <= 2
        )
    return out


def evaluate_matched(score, sets, nperm=NPERM_DEFAULT, seed=SEED):
    S = np.array([[score[i], *score[w]] for i, w in sets], float)  # set × (positive, negatives…)
    n, c = S.shape[0], S.shape[1] - 1
    lower = (S[:, :, None] > S[:, None, :]).sum(2)
    equal = (S[:, :, None] == S[:, None, :]).sum(2) - 1
    F = (lower + 0.5 * equal) / c  # F[s, j]: share of the other set members with a lower score than member j
    obs = float(F[:, 0].mean())
    rng = np.random.default_rng(seed)
    dist = F[np.arange(n), rng.integers(0, c + 1, size=(nperm, n))].mean(1)
    return {
        "sets": n,
        "negatives_per_positive": c,
        "value": obs,
        "p_perm": (1 + int((dist >= obs - 1e-12).sum())) / (nperm + 1),
        "random_mean": float(dist.mean()),
    }


# ---------- command line ----------


def signed2(x):
    return "-" if x is None else f"{x:+.2f}"


def read_persona_csv(path, required):
    """Rows and column names of a CSV with a persona column; exits when a required column is missing or a persona
    is empty."""
    rows, fields = read_csv(path, required)
    bad = sum(1 for row in rows if not (row.get("persona") or "").strip())
    if bad:
        fail(f"{path}: {bad} rows with an empty persona")
    return rows, fields


def as_dict(rows, path):
    """{persona: row}; exits when a persona repeats."""
    by_persona = {}
    for row in rows:
        if row["persona"] in by_persona:
            fail(f"{path}: repeated persona in row {len(by_persona) + 2}")
        by_persona[row["persona"]] = row
    return by_persona


def read_ranking(path):
    """Ranking file (columns persona,score) -> {persona: score}. Exits with code 2 on a missing column, an empty or
    repeated persona, a score that is not a finite number, or an empty file; a missing file raises
    FileNotFoundError (the runner collects the missing files and then stops with a list)."""
    scores = {}
    for p, row in as_dict(read_persona_csv(path, ["persona", "score"])[0], path).items():
        try:
            x = float(row["score"])
        except ValueError:
            fail(f"{path}: score is not a number: {row['score']!r}")
        if not math.isfinite(x):
            fail(f"{path}: score infinite or NaN")
        scores[p] = x
    if not scores:
        fail(f"{path}: empty ranking")
    return scores


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--labels", required=True)
    ap.add_argument("--ranking", required=True, nargs="+")
    ap.add_argument("--out", required=True)
    ap.add_argument("--seeds")
    ap.add_argument("--population")
    ap.add_argument("--k", default=",".join(map(str, K_DEFAULT)))
    ap.add_argument("--perm", type=int, default=NPERM_DEFAULT)
    ap.add_argument("--noise", default="")
    ap.add_argument("--stratum")
    ap.add_argument("--features")
    ap.add_argument("--per-positive", type=int, default=PER_POSITIVE)
    ap.add_argument("--pr")
    a = ap.parse_args()
    k_list = [int(x) for x in a.k.split(",")]
    noises = [float(x) for x in a.noise.split(",") if x]

    lab_rows, lab_fields = read_persona_csv(a.labels, ["persona"])
    labels = as_dict(lab_rows, a.labels)
    if a.stratum and a.stratum not in lab_fields:
        fail(f"{a.labels}: missing stratum column {a.stratum!r}")
    gain_lab = {}
    for p, w in labels.items():
        try:
            gain_lab[p] = float(w["gain"]) if "gain" in lab_fields and w["gain"] != "" else 1.0
        except ValueError:
            fail(f"{a.labels}: gain is not a number: {w['gain']!r}")
        if not gain_lab[p] > 0:
            fail(f"{a.labels}: gain must be > 0 (persona in a row of the labels file)")
    seeds = set(as_dict(read_persona_csv(a.seeds, ["persona"])[0], a.seeds)) if a.seeds else set()
    population = list(as_dict(read_persona_csv(a.population, ["persona"])[0], a.population)) if a.population else None
    features = None
    if a.features:
        f_rows, f_fields = read_persona_csv(a.features, ["persona"])
        cols = [k for k in f_fields if k != "persona"]
        if not cols:
            fail(f"{a.features}: no feature columns")
        try:
            features = {p: [float(w[k]) for k in cols] for p, w in as_dict(f_rows, a.features).items()}
        except ValueError:
            fail(f"{a.features}: a feature is not a number")
        if any(x < 0 or not math.isfinite(x) for v in features.values() for x in v):
            fail(f"{a.features}: features must be finite and >= 0 (log1p)")

    results, curves = [], []
    for path in a.ranking:
        rank = read_ranking(path)
        if population is not None:
            U0 = population
            setW = set(population)
            outside = sum(1 for p in rank if p not in setW)
        else:
            U0 = sorted(set(rank) | set(labels))
            outside = 0
        setU = set(U0)
        U = [p for p in U0 if p not in seeds]
        info = {
            "ranking": path,
            "ranking_personas_outside_population": outside,
            "seeds_excluded": len(setU & seeds),
            "positives_outside_population": sum(1 for p in labels if p not in setU),
            "positives_without_score": sum(1 for p in labels if p in setU and p not in seeds and p not in rank),
        }
        score = np.array([rank.get(p, -np.inf) for p in U])
        gain = np.array([gain_lab.get(p, 0.0) for p in U])
        try:
            info.update(evaluate(score, gain, k_list, a.perm, SEED, curve=bool(a.pr)))
        except ValueError as e:
            fail(f"{path}: {e}")
        for g in info.pop("pr_curve", []):
            curves.append({"ranking": path, **g})
        if noises:
            info["worst_case_noise"] = {}
            for f in noises:
                info["worst_case_noise"][str(f)] = evaluate_noise(score, gain, f, k_list, a.perm, SEED)
        if a.stratum:
            info["strata"] = {}
            for v in sorted({labels[p][a.stratum] for p in labels}):
                others = {p for p in labels if labels[p][a.stratum] != v}
                mask = np.array([p not in others for p in U])
                if (gain[mask] > 0).sum() == 0:
                    info["strata"][v] = {"positives": 0}
                    continue
                info["strata"][v] = evaluate(score[mask], gain[mask], k_list, a.perm, SEED)
        if features is not None:
            idx = [i for i, p in enumerate(U) if p in features]
            X = np.log1p(np.array([features[U[i]] for i in idx]))
            loc_pos = [j for j, i in enumerate(idx) if gain[i] > 0]
            loc_neg = [j for j, i in enumerate(idx) if gain[i] == 0]
            msets = match(X, loc_pos, loc_neg, a.per_positive, np.random.default_rng(SEED))
            wp = {"positives_without_features": int((gain > 0).sum()) - len(loc_pos)}
            if msets:
                wp.update(evaluate_matched(score[idx], msets, a.perm, SEED))
                wp["balance"] = balance(X, [i for i, _ in msets], loc_neg, msets, cols)
            info["matched_negatives"] = wp
        results.append(info)

        print(
            f"\n== {path}: N {info['N']}, positives {info['positives']} (without score "
            f"{info['positives_without_score']}, outside population {info['positives_outside_population']}), "
            f"seeds excluded {info['seeds_excluded']}"
        )
        print(f"{'metric':<11}{'value':>9}{'random':>9}{'p_perm':>10}{'p_hyperg':>11}")
        for n, v in info["metrics"].items():
            ph = f"{v['p_hypergeom']:.3g}" if "p_hypergeom" in v else "-"
            print(f"{n:<11}{v['value']:>9.4f}{v['random_mean']:>9.4f}{v['p_perm']:>10.3g}{ph:>11}")
        for f, w in info.get("worst_case_noise", {}).items():
            s = ", ".join(f"{n} {w[n]['value']:.3f} (p {w[n]['p_perm']:.3g})" for n in ("P@10", "AP", "AUC") if n in w)
            print(f"noise {f}: flipped {w['flipped_labels']}; {s or 'no positives'}")
        for v, w in info.get("strata", {}).items():
            if w.get("positives"):
                print(
                    f"stratum {v}: positives {w['positives']}, AP {w['metrics']['AP']['value']:.3f} "
                    f"(p {w['metrics']['AP']['p_perm']:.3g}), AUC {w['metrics']['AUC']['value']:.3f}"
                )
        if "matched_negatives" in info and "value" in info["matched_negatives"]:
            d = info["matched_negatives"]
            print(
                f"matched: {d['sets']} sets × {d['negatives_per_positive']}, score {d['value']:.3f} "
                f"(random {d['random_mean']:.3f}, p {d['p_perm']:.3g})"
            )
            for nm, b in d["balance"].items():
                verdict = "within thresholds" if b["within_thresholds"] else "OUTSIDE THRESHOLDS"
                print(
                    f"  balance {nm}: SMD before {signed2(b['smd_before'])}, after {signed2(b['smd_after'])}, "
                    f"variance ratio {signed2(b['variance_ratio_after'])} — {verdict}"
                )

    with open(a.out, "w", encoding="utf-8") as f:
        json.dump({"seed": SEED, "k": k_list, "results": results}, f, ensure_ascii=False, indent=1)
    if a.pr:
        with open(a.pr, "w", encoding="utf-8", newline="") as f:
            w = csv.DictWriter(f, fieldnames=["ranking", "recall", "precision"])
            w.writeheader()
            w.writerows(curves)


if __name__ == "__main__":
    main()
