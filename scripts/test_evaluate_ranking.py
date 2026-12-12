"""Tests of scripts/evaluate_ranking.py.  Run:  python -I -X utf8 scripts/test_evaluate_ranking.py

Checks independent of the code under test:
  - AP, nDCG (binary and graded, full and @k), AUC — comparison with scikit-learn (another implementation), with ties;
  - P@k with ties — mean over all orderings consistent with the scores (full enumeration of permutations);
  - "worst-case" noise — minimum over all choices of wrong labels (brute force);
  - permutation test — p for the ideal ranking = 1/(NPERM+1), for random ones ≈ uniform, agreement with hypergeom.;
  - command line — counters of positives without a score / seeds / population, exit code 2 on bad input;
  - "the test can fail" (B2): a deliberately broken metric must be detected.
"""
import itertools, json, os, subprocess, sys, tempfile
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import evaluate_ranking as er  # noqa: E402

try:
    from sklearn.metrics import average_precision_score, ndcg_score, roc_auc_score
except ImportError:  # sklearn is not a repository dependency — only a checking tool
    average_precision_score = None

K = (3, 5, 10)


def random_example(rng, N, graded=False, ties=True):
    s = rng.integers(0, max(2, N // 3), N).astype(float) if ties else rng.random(N)
    while True:
        y = rng.random(N) < rng.uniform(0.1, 0.6)
        if 0 < y.sum() < N:
            break
    z = np.where(y, rng.integers(1, 4, N) if graded else 1, 0).astype(float)
    return s, z


def metrics_no_perm(s, z, k=K):
    u = er.Layout(s, k)
    pos = np.flatnonzero(z > 0)
    return u.metrics(u.group[pos], z[pos], u.idcg(z[pos]))


def t_sklearn():
    if average_precision_score is None:
        print("  (skipped: no scikit-learn)")
        return
    rng = np.random.default_rng(1)
    for _ in range(400):
        N = int(rng.integers(4, 80))
        for graded in (False, True):
            s, z = random_example(rng, N, graded, ties=bool(rng.integers(2)))
            m = metrics_no_perm(s, z)
            y = (z > 0).astype(int)
            if not graded:
                if len(np.unique(s)) == N:  # sklearn computes AP with ties differently from McSherry–Najork
                    assert abs(m["AP"] - average_precision_score(y, s)) < 1e-12, ("AP", m["AP"], average_precision_score(y, s))
                assert abs(m["AUC"] - roc_auc_score(y, s)) < 1e-12, "AUC"
            assert abs(m["nDCG"] - ndcg_score([z], [s])) < 1e-12, "nDCG"
            for k in K:
                assert abs(m[f"nDCG@{k}"] - ndcg_score([z], [s], k=k)) < 1e-12, f"nDCG@{k}"


def ordering_metrics(p, z, k_list):
    """Metrics for one full ordering p (list of indices from the highest) — definitions without ties."""
    y = z[list(p)] > 0
    g = z[list(p)]
    m, N = y.sum(), len(p)
    out = {f"P@{k}": y[:k].sum() / k for k in k_list}
    hits = np.cumsum(y)
    out["AP"] = sum(hits[j] / (j + 1) for j in range(N) if y[j]) / m
    out["AUC"] = sum(int(y[i] and not y[j]) for i in range(N) for j in range(i + 1, N)) / (m * (N - m))
    d = 1 / np.log2(np.arange(2, N + 2))
    ideal = np.sort(g)[::-1]
    for k in list(k_list) + [None]:
        kk = N if k is None else k
        out["nDCG" if k is None else f"nDCG@{k}"] = (g[:kk] * d[:kk]).sum() / (ideal[:kk] * d[:kk]).sum()
    return out


def t_ties_mean():
    """Every metric with ties = mean over all orderings consistent with the scores (McSherry–Najork)."""
    rng = np.random.default_rng(2)
    for i in range(150):
        N = int(rng.integers(3, 8))
        s, z = random_example(rng, N, graded=i % 2 == 1)
        orders = [p for p in itertools.permutations(range(N)) if all(s[p[i]] >= s[p[i + 1]] for i in range(N - 1))]
        m = metrics_no_perm(s, z, k=(1, 2, 3))
        every = [ordering_metrics(p, z, (1, 2, 3)) for p in orders]
        for n in m:  # P@k, AP and AUC binary (gain > 0 = positive); nDCG with gains
            exp = np.mean([w[n] for w in every])
            assert abs(m[n] - exp) < 1e-12, (n, m[n], exp, s, z)


def t_extremes():
    s = np.arange(20, 0, -1).astype(float)
    z = np.zeros(20)
    z[:4] = 1
    m = metrics_no_perm(s, z)
    assert abs(m["AP"] - 1) < 1e-12 and abs(m["AUC"] - 1) < 1e-12 and abs(m["nDCG"] - 1) < 1e-12
    assert abs(m["P@3"] - 1) < 1e-12 and abs(m["P@5"] - 0.8) < 1e-12
    m = metrics_no_perm(-s, z)
    assert abs(m["AUC"]) < 1e-12


def t_noise():
    rng = np.random.default_rng(3)
    for i in range(1500):
        N = int(rng.integers(5, 12))
        s, z = random_example(rng, N, ties=i % 3 != 0)
        pos = np.flatnonzero(z > 0)
        if len(pos) < 2:
            continue
        for f in (0.2, 0.4, 0.6):
            z2, r = er.worst_case_noise(s, z, f)
            if r == 0 or r >= len(pos):
                continue
            assert (z2 > 0).sum() == len(pos) - r
            result = metrics_no_perm(s, z2)
            for ch in itertools.combinations(pos, r):
                z3 = z.copy()
                z3[list(ch)] = 0
                other = metrics_no_perm(s, z3)
                for n in result:
                    assert result[n] <= other[n] + 1e-12, ("noise is not the worst case", n, result[n], other[n], s, z)


def t_perm():
    s = np.arange(300, 0, -1).astype(float)
    z = np.zeros(300)
    z[:5] = 1
    r = er.evaluate(s, z, (10, 50), nperm=999)
    assert r["metrics"]["AP"]["p_perm"] == 1 / 1000
    assert abs(r["metrics"]["P@10"]["random_mean"] - 5 / 300) < 0.005
    rng = np.random.default_rng(4)
    ps, agree = [], []
    for _ in range(100):
        s = rng.random(200)
        z = np.zeros(200)
        z[rng.choice(200, 10, replace=False)] = 1
        r = er.evaluate(s, z, (10, 50), nperm=499, seed=int(rng.integers(1 << 30)))
        ps.append(r["metrics"]["AUC"]["p_perm"])
        mm = r["metrics"]["P@50"]
        agree.append(abs(mm["p_perm"] - mm["p_hypergeom"]))
    ps = np.array(ps)
    assert 0.4 < ps.mean() < 0.6 and (ps < 0.05).mean() <= 0.12, (ps.mean(), (ps < 0.05).mean())
    assert np.mean(agree) < 0.03, ("p_perm vs hypergeom", np.mean(agree))


def t_matched():
    rng = np.random.default_rng(5)
    N = 400
    X = rng.normal(size=(N, 2))
    pos = list(range(20))
    neg = list(range(20, N))
    sets = er.match(X, pos, neg, 5, rng)
    assert len(sets) == 20 and len({int(x) for _, w in sets for x in w}) == 100  # without replacement
    s = np.zeros(N)
    s[pos] = 10.0
    d = er.evaluate_matched(s, sets, nperm=999)
    assert d["value"] == 1.0 and d["p_perm"] < 0.01
    d = er.evaluate_matched(rng.random(N), sets, nperm=999)
    assert 0.25 < d["value"] < 0.75 and abs(d["random_mean"] - 0.5) < 0.02
    # balance: positives clearly more active → after matching |SMD| smaller than before and within thresholds
    X = np.log1p(np.column_stack([rng.lognormal(3, 1, N), rng.lognormal(5, 1, N)]))
    X[:20] += 1.0
    sets = er.match(X, pos, neg, 3, np.random.default_rng(6))
    b = er.balance(X, [i for i, _ in sets], neg, sets, ["posts", "tenure"])
    for nm in b:
        assert abs(b[nm]["smd_after"]) < abs(b[nm]["smd_before"]) and b[nm]["smd_before"] > 0.5, b
        assert b[nm]["within_thresholds"], b


def write(path, header, rows):
    with open(path, "w", encoding="utf-8", newline="") as f:
        f.write(header + "\n" + "".join(w + "\n" for w in rows))


def t_cli():
    d = tempfile.mkdtemp(prefix="test_evaluate_")
    personas = [f"f:p{i}" for i in range(60)]
    write(f"{d}/ranking.csv", "persona,score", [f"{p},{60 - i}" for i, p in enumerate(personas[:50])])
    write(f"{d}/labels.csv", "persona,tier", ["f:p1,gold", "f:p3,silver", "f:p55,gold", "f:p0,gold", "x:outside,gold"])
    write(f"{d}/seeds.csv", "persona", ["f:p0"])
    write(f"{d}/population.csv", "persona", personas)
    write(f"{d}/features.csv", "persona,posts", [f"{p},{i}" for i, p in enumerate(personas)])
    cmd = [sys.executable, "-I", "-X", "utf8", f"{HERE}/evaluate_ranking.py", "--labels", f"{d}/labels.csv",
           "--ranking", f"{d}/ranking.csv", "--seeds", f"{d}/seeds.csv", "--population", f"{d}/population.csv",
           "--perm", "199", "--noise", "0.3", "--stratum", "tier", "--features", f"{d}/features.csv",
           "--per-positive", "3", "--k", "5,10", "--pr", f"{d}/pr.csv", "--out", f"{d}/w.json"]
    p = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8")
    assert p.returncode == 0, p.stderr
    w = json.load(open(f"{d}/w.json", encoding="utf-8"))["results"][0]
    assert (w["N"], w["positives"], w["seeds_excluded"], w["positives_without_score"],
            w["positives_outside_population"]) == (59, 3, 1, 1, 1), w
    assert w["worst_case_noise"]["0.3"]["flipped_labels"] == 1
    assert w["strata"]["gold"]["positives"] == 2 and w["strata"]["silver"]["positives"] == 1
    assert w["strata"]["gold"]["N"] == 58  # silver removed from the population, not counted as a negative
    assert w["matched_negatives"]["sets"] == 3
    # bad input → exit code 2
    write(f"{d}/bad.csv", "persona,score", ["f:p1,1", "f:p1,2"])
    p = subprocess.run(cmd[:7] + ["--ranking", f"{d}/bad.csv", "--out", f"{d}/w2.json"], capture_output=True,
                       text=True, encoding="utf-8")
    assert p.returncode == 2 and "repeated" in p.stderr, (p.returncode, p.stderr)
    write(f"{d}/bad2.csv", "persona,value", ["f:p1,1"])  # no "score" column
    p = subprocess.run(cmd[:7] + ["--ranking", f"{d}/bad2.csv", "--out", f"{d}/w2.json"], capture_output=True,
                       text=True, encoding="utf-8")
    assert p.returncode == 2 and "missing columns" in p.stderr, (p.returncode, p.stderr)


def t_can_fail():
    if average_precision_score is None:
        return
    orig = er.Layout.metrics

    def broken(self, gr, z, idcg):
        m = orig(self, gr, z, idcg)
        m["AP"] += 1e-6
        return m
    er.Layout.metrics = broken
    try:
        t_sklearn()
    except AssertionError:
        pass
    else:
        raise AssertionError("the scikit-learn test did not detect the broken AP metric")
    finally:
        er.Layout.metrics = orig

    def ap_sklearn(self, gr, z, idcg):  # sklearn convention for ties — wrong with respect to McSherry–Najork
        m = orig(self, gr, z, idcg)
        gs = np.sort(gr)
        m["AP"] = float((np.searchsorted(gs, gs, side="right") / self.cum_size[gs]).sum() / len(gr))
        return m
    er.Layout.metrics = ap_sklearn
    try:
        t_ties_mean()
    except AssertionError:
        return
    finally:
        er.Layout.metrics = orig
    raise AssertionError("the ties test did not distinguish AP in the sklearn convention from the mean over orderings")


if __name__ == "__main__":
    errors = 0
    for name, t in list(globals().items()):
        if name.startswith("t_") and callable(t):
            try:
                t()
                print(f"OK     {name}")
            except AssertionError as e:
                errors += 1
                print(f"ERROR  {name}: {e}")
    print("ALL OK" if errors == 0 else f"ERRORS: {errors}")
    sys.exit(1 if errors else 0)
