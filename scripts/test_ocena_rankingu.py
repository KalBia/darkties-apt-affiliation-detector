"""Testy scripts/ocena_rankingu.py.  Uruchomienie:  python -I -X utf8 scripts/test_ocena_rankingu.py

Kontrole niezależne od testowanego kodu:
  - AP, nDCG (binarny i stopniowany, pełny i @k), AUC — porównanie ze scikit-learn (inna implementacja), z remisami;
  - P@k z remisami — średnia po wszystkich porządkach zgodnych z wynikami (pełny przegląd permutacji);
  - szum „najgorszy” — minimum po wszystkich wyborach błędnych etykiet (przegląd siłowy);
  - test permutacyjny — p dla rankingu idealnego = 1/(NPERM+1), dla losowych ≈ jednostajne, zgodność z hipergeom.;
  - wiersz poleceń — liczniki pozytywów bez wyniku / ziaren / populacji, kod 2 przy błędnym wejściu;
  - „test umie zawieść” (B2): celowo zepsuta metryka musi zostać wykryta.
"""
import itertools, json, os, subprocess, sys, tempfile
import numpy as np

TU = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, TU)
import ocena_rankingu as orr  # noqa: E402

try:
    from sklearn.metrics import average_precision_score, ndcg_score, roc_auc_score
except ImportError:  # sklearn nie jest zależnością repo — tylko narzędziem kontroli
    average_precision_score = None

K = (3, 5, 10)


def losowy_przyklad(rng, N, stopniowany=False, remisy=True):
    s = rng.integers(0, max(2, N // 3), N).astype(float) if remisy else rng.random(N)
    while True:
        y = rng.random(N) < rng.uniform(0.1, 0.6)
        if 0 < y.sum() < N:
            break
    z = np.where(y, rng.integers(1, 4, N) if stopniowany else 1, 0).astype(float)
    return s, z


def metryki_bez_perm(s, z, k=K):
    u = orr.Uklad(s, k)
    pos = np.flatnonzero(z > 0)
    return u.metryki(u.grupa[pos], z[pos], u.idcg(z[pos]))


def t_sklearn():
    if average_precision_score is None:
        print("  (pominięte: brak scikit-learn)")
        return
    rng = np.random.default_rng(1)
    for _ in range(400):
        N = int(rng.integers(4, 80))
        for stop in (False, True):
            s, z = losowy_przyklad(rng, N, stop, remisy=bool(rng.integers(2)))
            m = metryki_bez_perm(s, z)
            y = (z > 0).astype(int)
            if not stop:
                if len(np.unique(s)) == N:  # sklearn liczy AP z remisami inaczej niż McSherry–Najork
                    assert abs(m["AP"] - average_precision_score(y, s)) < 1e-12, ("AP", m["AP"], average_precision_score(y, s))
                assert abs(m["AUC"] - roc_auc_score(y, s)) < 1e-12, "AUC"
            assert abs(m["nDCG"] - ndcg_score([z], [s])) < 1e-12, "nDCG"
            for k in K:
                assert abs(m[f"nDCG@{k}"] - ndcg_score([z], [s], k=k)) < 1e-12, f"nDCG@{k}"


def metryki_porzadku(p, z, k_list):
    """Metryki dla jednego pełnego porządku p (lista indeksów od najwyższego) — definicje bez remisów."""
    y = z[list(p)] > 0
    g = z[list(p)]
    m, N = y.sum(), len(p)
    out = {f"P@{k}": y[:k].sum() / k for k in k_list}
    traf = np.cumsum(y)
    out["AP"] = sum(traf[j] / (j + 1) for j in range(N) if y[j]) / m
    out["AUC"] = sum(int(y[i] and not y[j]) for i in range(N) for j in range(i + 1, N)) / (m * (N - m))
    d = 1 / np.log2(np.arange(2, N + 2))
    idl = np.sort(g)[::-1]
    for k in list(k_list) + [None]:
        kk = N if k is None else k
        out["nDCG" if k is None else f"nDCG@{k}"] = (g[:kk] * d[:kk]).sum() / (idl[:kk] * d[:kk]).sum()
    return out


def t_remisy_srednia():
    """Każda metryka z remisami = średnia po wszystkich porządkach zgodnych z wynikami (McSherry–Najork)."""
    rng = np.random.default_rng(2)
    for i in range(150):
        N = int(rng.integers(3, 8))
        s, z = losowy_przyklad(rng, N, stopniowany=i % 2 == 1)
        porz = [p for p in itertools.permutations(range(N)) if all(s[p[i]] >= s[p[i + 1]] for i in range(N - 1))]
        m = metryki_bez_perm(s, z, k=(1, 2, 3))
        wszystkie = [metryki_porzadku(p, z, (1, 2, 3)) for p in porz]
        for n in m:  # P@k, AP i AUC binarne (zysk > 0 = pozytyw); nDCG z zyskami
            ocz = np.mean([w[n] for w in wszystkie])
            assert abs(m[n] - ocz) < 1e-12, (n, m[n], ocz, s, z)


def t_skrajne():
    s = np.arange(20, 0, -1).astype(float)
    z = np.zeros(20)
    z[:4] = 1
    m = metryki_bez_perm(s, z)
    assert abs(m["AP"] - 1) < 1e-12 and abs(m["AUC"] - 1) < 1e-12 and abs(m["nDCG"] - 1) < 1e-12
    assert abs(m["P@3"] - 1) < 1e-12 and abs(m["P@5"] - 0.8) < 1e-12
    m = metryki_bez_perm(-s, z)
    assert abs(m["AUC"]) < 1e-12


def t_szum():
    rng = np.random.default_rng(3)
    for i in range(1500):
        N = int(rng.integers(5, 12))
        s, z = losowy_przyklad(rng, N, remisy=i % 3 != 0)
        pos = np.flatnonzero(z > 0)
        if len(pos) < 2:
            continue
        for f in (0.2, 0.4, 0.6):
            z2, r = orr.najgorszy_szum(s, z, f)
            if r == 0 or r >= len(pos):
                continue
            assert (z2 > 0).sum() == len(pos) - r
            wynik = metryki_bez_perm(s, z2)
            for zb in itertools.combinations(pos, r):
                z3 = z.copy()
                z3[list(zb)] = 0
                inne = metryki_bez_perm(s, z3)
                for n in wynik:
                    assert wynik[n] <= inne[n] + 1e-12, ("szum nie jest najgorszy", n, wynik[n], inne[n], s, z)


def t_perm():
    s = np.arange(300, 0, -1).astype(float)
    z = np.zeros(300)
    z[:5] = 1
    r = orr.ocen(s, z, (10, 50), nperm=999)
    assert r["metryki"]["AP"]["p_perm"] == 1 / 1000
    assert abs(r["metryki"]["P@10"]["losowo_srednio"] - 5 / 300) < 0.005
    rng = np.random.default_rng(4)
    ps, zgod = [], []
    for _ in range(100):
        s = rng.random(200)
        z = np.zeros(200)
        z[rng.choice(200, 10, replace=False)] = 1
        r = orr.ocen(s, z, (10, 50), nperm=499, seed=int(rng.integers(1 << 30)))
        ps.append(r["metryki"]["AUC"]["p_perm"])
        mm = r["metryki"]["P@50"]
        zgod.append(abs(mm["p_perm"] - mm["p_hipergeom"]))
    ps = np.array(ps)
    assert 0.4 < ps.mean() < 0.6 and (ps < 0.05).mean() <= 0.12, (ps.mean(), (ps < 0.05).mean())
    assert np.mean(zgod) < 0.03, ("p_perm vs hipergeom", np.mean(zgod))


def t_dopasowane():
    rng = np.random.default_rng(5)
    N = 400
    X = rng.normal(size=(N, 2))
    pos = list(range(20))
    neg = list(range(20, N))
    zest = orr.dopasuj(X, pos, neg, 5, rng)
    assert len(zest) == 20 and len({int(x) for _, w in zest for x in w}) == 100  # bez zwracania
    s = np.zeros(N)
    s[pos] = 10.0
    d = orr.ocen_dopasowane(s, zest, nperm=999)
    assert d["wartosc"] == 1.0 and d["p_perm"] < 0.01
    d = orr.ocen_dopasowane(rng.random(N), zest, nperm=999)
    assert 0.25 < d["wartosc"] < 0.75 and abs(d["losowo_srednio"] - 0.5) < 0.02
    # równowaga: pozytywy wyraźnie aktywniejsze → po dopasowaniu |SMD| mniejsze niż przed i w progach
    X = np.log1p(np.column_stack([rng.lognormal(3, 1, N), rng.lognormal(5, 1, N)]))
    X[:20] += 1.0
    zest = orr.dopasuj(X, pos, neg, 3, np.random.default_rng(6))
    b = orr.rownowaga(X, [i for i, _ in zest], neg, zest, ["posty", "staz"])
    for nm in b:
        assert abs(b[nm]["smd_po"]) < abs(b[nm]["smd_przed"]) and b[nm]["smd_przed"] > 0.5, b
        assert b[nm]["w_progach"], b


def zapisz(sciezka, naglowek, wiersze):
    with open(sciezka, "w", encoding="utf-8", newline="") as f:
        f.write(naglowek + "\n" + "".join(w + "\n" for w in wiersze))


def t_cli():
    d = tempfile.mkdtemp(prefix="test_ocena_")
    persony = [f"f:p{i}" for i in range(60)]
    zapisz(f"{d}/ranking.csv", "persona,wynik", [f"{p},{60 - i}" for i, p in enumerate(persony[:50])])
    zapisz(f"{d}/etykiety.csv", "persona,tier", ["f:p1,gold", "f:p3,silver", "f:p55,gold", "f:p0,gold", "x:spoza,gold"])
    zapisz(f"{d}/ziarna.csv", "persona", ["f:p0"])
    zapisz(f"{d}/wszystkie.csv", "persona", persony)
    zapisz(f"{d}/cechy.csv", "persona,posty", [f"{p},{i}" for i, p in enumerate(persony)])
    cmd = [sys.executable, "-I", "-X", "utf8", f"{TU}/ocena_rankingu.py", "--etykiety", f"{d}/etykiety.csv",
           "--ranking", f"{d}/ranking.csv", "--ziarna", f"{d}/ziarna.csv", "--wszystkie", f"{d}/wszystkie.csv",
           "--perm", "199", "--szum", "0.3", "--warstwa", "tier", "--cechy", f"{d}/cechy.csv", "--na-pozytyw", "3",
           "--k", "5,10", "--pr", f"{d}/pr.csv", "--wyj", f"{d}/w.json"]
    p = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8")
    assert p.returncode == 0, p.stderr
    w = json.load(open(f"{d}/w.json", encoding="utf-8"))["wyniki"][0]
    assert (w["N"], w["pozytywy"], w["ziarna_wylaczone"], w["pozytywy_bez_wyniku"], w["pozytywy_poza_populacja"]) \
        == (59, 3, 1, 1, 1), w
    assert w["szum_najgorszy"]["0.3"]["zmienione_etykiety"] == 1
    assert w["warstwy"]["gold"]["pozytywy"] == 2 and w["warstwy"]["silver"]["pozytywy"] == 1
    assert w["warstwy"]["gold"]["N"] == 58  # silver usunięty z populacji, nie liczony jako negatyw
    assert w["dopasowane_negatywy"]["zestawy"] == 3
    # błędne wejście → kod 2
    zapisz(f"{d}/zly.csv", "persona,wynik", ["f:p1,1", "f:p1,2"])
    p = subprocess.run(cmd[:7] + ["--ranking", f"{d}/zly.csv", "--wyj", f"{d}/w2.json"], capture_output=True,
                       text=True, encoding="utf-8")
    assert p.returncode == 2 and "powtórzona" in p.stderr, (p.returncode, p.stderr)
    zapisz(f"{d}/zly2.csv", "persona,score", ["f:p1,1"])
    p = subprocess.run(cmd[:7] + ["--ranking", f"{d}/zly2.csv", "--wyj", f"{d}/w2.json"], capture_output=True,
                       text=True, encoding="utf-8")
    assert p.returncode == 2 and "brak kolumn" in p.stderr, (p.returncode, p.stderr)


def t_umie_zawiesc():
    if average_precision_score is None:
        return
    oryg = orr.Uklad.metryki

    def zepsuta(self, gr, z, idcg):
        m = oryg(self, gr, z, idcg)
        m["AP"] += 1e-6
        return m
    orr.Uklad.metryki = zepsuta
    try:
        t_sklearn()
    except AssertionError:
        pass
    else:
        raise AssertionError("test ze scikit-learn nie wykrył zepsutej metryki AP")
    finally:
        orr.Uklad.metryki = oryg

    def ap_sklearn(self, gr, z, idcg):  # konwencja sklearn przy remisach — błędna względem McSherry–Najork
        m = oryg(self, gr, z, idcg)
        gs = np.sort(gr)
        m["AP"] = float((np.searchsorted(gs, gs, side="right") / self.cum_rozm[gs]).sum() / len(gr))
        return m
    orr.Uklad.metryki = ap_sklearn
    try:
        t_remisy_srednia()
    except AssertionError:
        return
    finally:
        orr.Uklad.metryki = oryg
    raise AssertionError("test remisów nie odróżnił AP w konwencji sklearn od średniej po porządkach")


if __name__ == "__main__":
    bledy = 0
    for nazwa, t in list(globals().items()):
        if nazwa.startswith("t_") and callable(t):
            try:
                t()
                print(f"OK    {nazwa}")
            except AssertionError as e:
                bledy += 1
                print(f"BŁĄD  {nazwa}: {e}")
    print("WSZYSTKO OK" if bledy == 0 else f"BŁĘDÓW: {bledy}")
    sys.exit(1 if bledy else 0)
