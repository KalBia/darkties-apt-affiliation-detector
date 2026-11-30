"""Runner oceny po podziałach — protokół oceny v0 (docs/evaluation_protocol.md §1, §4–9); krok 3 z 3.

Czyta podziały (podzialy_buduj.py) i rankingi metod (`<rankingi>/<metoda>/<jednostka>/<fold_id>.csv`, `persona,wynik`),
liczy wynik zbiorczy i testy. Brak pliku rankingu dla któregokolwiek ocenianego podziału = błąd (kod 2): metoda nie
może pominąć trudnych podziałów.

METRYKI na personę testową w jej podziale. Populacja oceniana = populacja forum − ziarna − persony wyłączone.
Remisy = wartość oczekiwana po losowym porządku remisu (McSherry i Najork, ECIR 2008).
  R@k     czułość w top-k: prawdopodobieństwo, że persona jest wśród k pierwszych (protokół §1: R@50 wynik główny
          [Predykcja]; Kloumann, Ugander i Kleinberg, PNAS 2017 — czułość na ukrytych członkach).
  AUC     odsetek pozostałych person populacji ocenianej z niższym wynikiem (remis = 1/2); inne persony testowe
          liczone jak negatywy (różnica rzędu 1/N).
  R@FPb   czułość przy budżecie b fałszywych alarmów: P(przed personą jest < b person nietestowych) — H3 „matched
          false-positive budgets” [Predykcja: definicja do uzgodnienia z E4a]; tylko opisowo (bez testu).
AGREGACJA [Predykcja, protokół §6]: persona → blok (średnia po wystąpieniach) → jednostka (średnia po blokach) →
całość (średnia po jednostkach). Każdy aktor (blok) waży tyle samo w jednostce, każda jednostka tyle samo w całości.

TESTY
  warunkowy  dla każdego podziału persony testowe zastąpione losowymi (bez zwracania) z populacji ocenianej tego
             podziału; ta sama agregacja; p = (b+1)/(m+1), jednostronnie (Phipson i Smyth 2010); --perm [10 000].
             Hipoteza zerowa: przy danym rankingu persony testowe są wymienne z innymi kandydatami. Nie uwzględnia,
             że ziarna to też etykiety — dlatego dla tanich metod liczony jest też test pełny [Predykcja].
  pełny      --zerowe-metoda M: zbiory zerowe z folds_zerowe.csv (losowe persony bez etykiet o tej samej strukturze
             bloków) przechodzą całe loo z metodą M liczoną w pamięci (rankingi_bazowe.rankuj); obserwowana wartość
             z plików metody M; kontrola zgodności: ranking z pamięci = ranking z pliku dla pierwszego podziału.
  szum       --szum f: najgorszy przypadek szumu po stronie oceny (DP 4.1, 4.6) — w każdej jednostce usunięte
             ceil(f·B) bloków o najlepszej wartości danej metryki, potem test warunkowy na reszcie (protokół §9;
             usunięcie najlepszych pozytywów = minimum dla P@k, AP, AUC — test_ocena_rankingu.py).
  dopasowane --cechy C.csv: dla każdej persony testowej --na-pozytyw [5] negatywów z jej podziału, zachłannie,
             odległość Mahalanobisa na log1p cech (Stuart 2010; ocena_rankingu.dopasuj); statystyka = odsetek
             dopasowanych z niższym wynikiem (remis 1/2), ta sama agregacja; permutacja wewnątrz zestawów;
             równowaga |SMD| < 0,25, wariancje 0,5–2 (ocena_rankingu.rownowaga). Dopasowanie nie zależy od metody.
  porównania sparowane: każda para metod, różnice wartości bloków, zmiana znaków na blokach, dwustronnie, Holm
             w rodzinie (schemat × metryka) — jak scripts/e6_analiza.py.
  konfirmacyjne: na metodę, schemat loo: {R@k_gl (test pełny, gdy policzony, inaczej warunkowy), dopasowane} + Holm.
WARSTWY (--graf; protokół §7): tier bloku, tercyl centralności ziaren (średni percentyl stopnia ziaren w grafie
forum: < 1/3, < 2/3, ≥ 2/3 [Predykcja]), osiągalność (ścieżka do któregoś ziarna), bezpośrednia więź z ziarnem.
Krzywa ziaren (schemat krzywa): wartości według liczby bloków-ziaren, bez testu.

Użycie:
    python -I -X utf8 scripts/ocena_podzialow.py --podzialy dane/podzialy --rankingi dane/rankingi --wyj wynik.json
        [--metody ppr0.5,stopien] [--schematy loo,blok,krzywa,dowod,dokument] [--k 10,50,200] [--fp 10,50,200]
        [--perm 10000] [--szum 0.2] [--cechy C.csv --na-pozytyw 5] [--graf forum=graf.csv …]
        [--zerowe-metoda ppr0.5] [--na-blok bloki.csv]
Wyjście: JSON z agregatami (bez nazw person); --na-blok: wartości na blok (aktor_id, bez treści) — tylko lokalnie.
"""
import argparse, csv, json, math, os, sys
from collections import Counter, defaultdict
import numpy as np
from scipy.sparse.csgraph import connected_components
from scipy.stats import rankdata

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from ocena_rankingu import dopasuj, rownowaga  # noqa: E402
from rankingi_bazowe import METODY, czytaj_podzialy, rankuj, wczytaj_grafy, ziarno_podzialu  # noqa: E402

SEED = 2026
NPERM = 10000
SCHEMATY = ["loo", "blok", "krzywa", "dowod", "dokument"]
Z_TESTEM = ("loo", "blok", "dowod", "dokument")


def blad(msg):
    print("BŁĄD:", msg, file=sys.stderr)
    sys.exit(2)


def czytaj_ranking(sciezka):
    if not os.path.exists(sciezka):
        raise FileNotFoundError(sciezka)
    d = {}
    with open(sciezka, encoding="utf-8-sig", newline="") as f:
        r = csv.DictReader(f)
        if not r.fieldnames or "persona" not in r.fieldnames or "wynik" not in r.fieldnames:
            blad(f"{sciezka}: oczekiwane kolumny persona,wynik")
        for w in r:
            p = w["persona"]
            if p in d:
                blad(f"{sciezka}: powtórzona persona")
            try:
                x = float(w["wynik"])
            except ValueError:
                blad(f"{sciezka}: wynik nie jest liczbą")
            if not math.isfinite(x):
                blad(f"{sciezka}: wynik nieskończony lub NaN")
            d[p] = x
    return d


def wartosci_osoby(w_E, w_t):
    """Liczba person populacji ocenianej (w_E, zawiera personę) z wyższym i równym wynikiem (bez niej samej)."""
    return int((w_E > w_t).sum()), int((w_E == w_t).sum()) - 1


def hit(k, wyzej, remis):
    return np.clip(k - wyzej, 0, remis + 1) / (remis + 1)


class Podzial:
    """Jeden podział × jedna metoda: wartości metryk dla KAŻDEJ persony populacji ocenianej (do testu warunkowego)
    i dla person testowych."""

    def __init__(self, pop, d, ranking, k_list, fp_list):
        ziarna, wyl = set(d["seed"]), d["wyl"]
        E = [p for p in pop if p not in ziarna and p not in wyl]
        poz = {p: i for i, p in enumerate(E)}
        brak = [p for p, _ in d["test"] if p not in poz]
        if brak:
            raise ValueError(f"persony testowe spoza populacji ocenianej: {len(brak)}")
        self.n = n = len(E)
        w = np.array([ranking.get(p, -np.inf) for p in E])
        self._rk = ranking
        kol = np.argsort(-w, kind="stable")
        s = w[kol]
        nowa = np.ones(n, bool)
        nowa[1:] = s[1:] != s[:-1]
        gid = np.cumsum(nowa) - 1
        start = np.flatnonzero(nowa)
        rozm = np.diff(np.append(start, n))
        g = np.empty(n, np.int64)
        g[kol] = gid
        wyzej, remis = start[g], rozm[g] - 1
        self.arr = {f"R@{k}": hit(k, wyzej, remis) for k in k_list}
        self.arr["AUC"] = (n - 1 - wyzej - remis + 0.5 * remis) / max(n - 1, 1)
        self.test = [(p, b, poz[p]) for p, b in d["test"]]
        ti = np.array([i for _, _, i in self.test])
        wt = w[ti]
        self.fp = {}
        for b in fp_list:
            v = []
            for j, i in enumerate(ti):
                inne = np.delete(wt, j)
                s_neg = wyzej[i] - int((inne > w[i]).sum())
                t_neg = remis[i] - int((inne == w[i]).sum())
                v.append(float(np.clip(b - s_neg, 0, t_neg + 1) / (t_neg + 1)))
            self.fp[f"R@FP{b}"] = v

    def wynik(self, p):
        return self._rk.get(p, -np.inf)


def wagi(wiersze):
    n_ub = Counter((r["u"], r["b"]) for r in wiersze)
    B_u = Counter(u for u, _ in n_ub)
    U = len(B_u)
    return np.array([1.0 / U / B_u[r["u"]] / n_ub[(r["u"], r["b"])] for r in wiersze])


def losuj_bez_powtorzen(rng, n, t, P):
    if t > n:
        raise ValueError("więcej person testowych niż populacji")
    d = rng.integers(0, n, size=(P, t))
    if t > 1:
        while True:
            s = np.sort(d, 1)
            zle = (s[:, 1:] == s[:, :-1]).any(1)
            if not zle.any():
                break
            d[zle] = rng.integers(0, n, size=(int(zle.sum()), t))
    return d


def test_warunkowy(wiersze, podzialy, metryki, nperm, seed):
    w = wagi(wiersze)
    X = np.array([[r["x"][m] for m in metryki] for r in wiersze])
    obs = w @ X
    perm = np.zeros((nperm, len(metryki)))
    rng = np.random.default_rng(seed)
    po = defaultdict(list)
    for j, r in enumerate(wiersze):
        po[(r["u"], r["f"])].append(j)
    for klucz in sorted(po):
        idx = po[klucz]
        P = podzialy[klucz]
        los = losuj_bez_powtorzen(rng, P.n, len(idx), nperm)
        for mi, m in enumerate(metryki):
            perm[:, mi] += P.arr[m][los] @ w[idx]
    return {m: {"wartosc": float(obs[mi]),
                "p_warunkowe": (1 + int((perm[:, mi] >= obs[mi] - 1e-12).sum())) / (nperm + 1),
                "losowo_srednio": float(perm[:, mi].mean())} for mi, m in enumerate(metryki)}


def wartosci_blokow(wiersze, m):
    s, n = defaultdict(float), Counter()
    for r in wiersze:
        s[(r["u"], r["b"])] += r["x"][m]
        n[(r["u"], r["b"])] += 1
    return {k: s[k] / n[k] for k in s}


def opis(wiersze, metryki):
    w = wagi(wiersze)
    return {m: float(w @ np.array([r["x"][m] for r in wiersze])) for m in metryki}


def szum_oceny(wiersze, podzialy, metryki, f, nperm, seed):
    out = {}
    for m in metryki:
        bv = wartosci_blokow(wiersze, m)
        usun = set()
        for u in sorted({u for u, _ in bv}):
            bl = sorted((b for uu, b in bv if uu == u), key=lambda b: (-bv[(u, b)], b))
            usun |= {(u, b) for b in bl[:math.ceil(f * len(bl) - 1e-9)]}
        reszta = [r for r in wiersze if (r["u"], r["b"]) not in usun]
        wpis = {"usuniete_bloki": len(usun), "bloki_przed": len(bv)}
        if reszta:
            wpis.update(test_warunkowy(reszta, podzialy, [m], nperm, seed)[m])
        out[m] = wpis
    return out


def holm(p):
    p = np.asarray(p, float)
    kol = np.argsort(p)
    adj, run = np.empty(len(p)), 0.0
    for i, j in enumerate(kol):
        run = max(run, (len(p) - i) * p[j])
        adj[j] = min(run, 1.0)
    return adj.tolist()


def porownania(bloki_metod, nperm, seed):
    """bloki_metod: {metoda: {(u, b): wartość}} → lista porównań par z p dwustronnym (zmiana znaków) i Holmem."""
    met = sorted(bloki_metod)
    klucze = sorted(set.intersection(*(set(v) for v in bloki_metod.values()))) if met else []
    if len(met) < 2 or not klucze:
        return []
    B_u = Counter(u for u, _ in klucze)
    w = np.array([1.0 / len(B_u) / B_u[u] for u, _ in klucze])
    rng = np.random.default_rng(seed)
    znaki = rng.choice([-1.0, 1.0], size=(nperm, len(klucze)))
    out = []
    for i, a in enumerate(met):
        for b in met[i + 1:]:
            d = np.array([bloki_metod[a][k] - bloki_metod[b][k] for k in klucze])
            obs = float(w @ d)
            pr = (znaki * d) @ w
            out.append({"a": a, "b": b, "roznica_a_minus_b": obs, "bloki": len(klucze),
                        "p_dwustronne": (1 + int((np.abs(pr) >= abs(obs) - 1e-12).sum())) / (nperm + 1)})
    for o, h in zip(out, holm([o["p_dwustronne"] for o in out])):
        o["p_holm"] = h
    return out


class Struktura:
    def __init__(self, G):
        self.G = G
        n = len(G.wezly)
        self.perc = (rankdata(G.st) - 1) / max(n - 1, 1)
        _, self.skl = connected_components(G.A, directed=False)

    def warstwy(self, ziarna, persona):
        G = self.G
        zi = [G.idx[p] for p in ziarna if p in G.idx]
        c = float(np.sum([self.perc[i] for i in zi]) / len(ziarna)) if ziarna else 0.0
        terc = "niska" if c < 1 / 3 else ("srednia" if c < 2 / 3 else "wysoka")
        t = G.idx.get(persona)
        osi = t is not None and any(self.skl[t] == self.skl[i] for i in zi)
        sas = t is not None and bool(zi) and G.A[t, zi].nnz > 0
        return {"centralnosc_ziaren": terc, "osiagalna": "tak" if osi else "nie",
                "wiez_z_ziarnem": "tak" if sas else "nie"}


def main(argv=None):
    ocen(argv)
    return 0


def ocen(argv=None, dostawca=None, grafy=None):
    """Cała ocena; zwraca słownik wyniku. dostawca(metoda, jednostka, fold_id) → {persona: wynik} zastępuje czytanie
    plików rankingów (sterownik E6 liczy rankingi w pamięci tą samą funkcją rankuj); grafy — już wczytane grafy forów."""
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--podzialy", required=True)
    ap.add_argument("--rankingi")
    ap.add_argument("--wyj")
    ap.add_argument("--cicho", action="store_true")
    ap.add_argument("--metody")
    ap.add_argument("--schematy", default=",".join(SCHEMATY))
    ap.add_argument("--k", default="10,50,200")
    ap.add_argument("--k-glowne", type=int, default=50)
    ap.add_argument("--fp", default="10,50,200")
    ap.add_argument("--perm", type=int, default=NPERM)
    ap.add_argument("--szum", default="0.2")
    ap.add_argument("--cechy")
    ap.add_argument("--na-pozytyw", type=int, default=5)
    ap.add_argument("--graf", action="append", default=[])
    ap.add_argument("--zerowe-metoda")
    ap.add_argument("--na-blok")
    a = ap.parse_args(argv)
    k_list = [int(x) for x in a.k.split(",") if x]
    fp_list = [int(x) for x in a.fp.split(",") if x]
    if a.k_glowne not in k_list:
        blad("--k-glowne musi być na liście --k")
    szumy = [float(x) for x in a.szum.split(",") if x]
    schematy = [s for s in a.schematy.split(",") if s]
    if set(schematy) - set(SCHEMATY):
        blad(f"nieznane schematy {sorted(set(schematy) - set(SCHEMATY))}")
    metryki = [f"R@{k}" for k in k_list] + ["AUC"]
    glowna = f"R@{a.k_glowne}"
    man = json.load(open(os.path.join(a.podzialy, "manifest.json"), encoding="utf-8"))
    jednostki = sorted(man["jednostki"])
    if dostawca is None and not a.rankingi:
        blad("--rankingi wymagane (katalog z rankingami metod)")
    if a.metody:
        metody = [m for m in a.metody.split(",") if m]
    elif dostawca is not None:
        blad("--metody wymagane przy rankingach z pamięci")
    else:
        metody = sorted(d for d in os.listdir(a.rankingi) if os.path.isdir(os.path.join(a.rankingi, d))) \
            if os.path.isdir(a.rankingi) else []
    wynik = {"parametry": {k: v for k, v in vars(a).items()}, "manifest_podzialow": man.get("parametry"),
             "jednostki": len(jednostki), "odrzucone_jednostki": len(man.get("odrzucone", [])), "metody": {}}
    if not jednostki or not metody:
        wynik["uwaga"] = "brak jednostek spełniających warunki protokołu" if not jednostki else "brak metod"
        if a.wyj:
            json.dump(wynik, open(a.wyj, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
        if not a.cicho:
            print(wynik["uwaga"])
        return wynik
    if a.zerowe_metoda and a.zerowe_metoda not in metody:
        blad("--zerowe-metoda musi być jedną z ocenianych metod (obserwowana wartość z jej plików)")
    if a.zerowe_metoda and a.zerowe_metoda not in METODY:
        blad(f"--zerowe-metoda: tylko metody wbudowane {METODY}")
    grafy = grafy if grafy is not None else wczytaj_grafy(a.graf)
    strukt = {f: Struktura(G) for f, G in grafy.items()}
    pop, foldy, meta = {}, {}, {}
    for u in jednostki:
        kat = os.path.join(a.podzialy, u)
        pop[u] = [w["persona"] for w in csv.DictReader(open(os.path.join(kat, "population.csv"), encoding="utf-8"))]
        foldy[u] = czytaj_podzialy(os.path.join(kat, "folds.csv"), set(schematy))
        meta[u] = {}
        for w in csv.DictReader(open(os.path.join(kat, "bloki.csv"), encoding="utf-8")):
            meta[u][w["blok"]] = {"tier": w["tier"], "aktorzy": w["aktorzy"], "dowod": w["dowod"]}
    warstwy = {}  # (u, f, persona) → warstwy (niezależne od metody)
    for u in jednostki:
        f_ = man["jednostki"][u]["forum"]
        for fid, d in foldy[u].items():
            for p, b in d["test"]:
                ws = {"tier": meta[u][b]["tier"]}
                if f_ in strukt:
                    ws.update(strukt[f_].warstwy(d["seed"], p))
                warstwy[(u, fid, p)] = ws

    cechy = None
    if a.cechy:
        cechy = {}
        with open(a.cechy, encoding="utf-8-sig", newline="") as fh:
            r = csv.DictReader(fh)
            kol = [k for k in r.fieldnames if k != "persona"]
            for w in r:
                v = [float(w[k]) for k in kol]
                if any(x < 0 or not math.isfinite(x) for x in v):
                    blad(f"{a.cechy}: cechy muszą być skończone i >= 0")
                cechy[w["persona"]] = v
    zestawy, rown = {}, {}
    if cechy is not None:
        for s in schematy:
            if s not in Z_TESTEM:
                continue
            zs, Xp, Xd, pula = [], [], [], {}
            for u in jednostki:
                for fid, d in sorted(foldy[u].items()):
                    if d["schemat"] != s:
                        continue
                    zi, test = set(d["seed"]), {p for p, _ in d["test"]}
                    E = [p for p in pop[u] if p not in zi and p not in d["wyl"] and p in cechy]
                    X = np.log1p(np.array([cechy[p] for p in E])) if E else np.zeros((0, len(kol)))
                    lp = [i for i, p in enumerate(E) if p in test]
                    ln = [i for i, p in enumerate(E) if p not in test]
                    if not lp or len(ln) < a.na_pozytyw:
                        continue
                    rng = np.random.default_rng(ziarno_podzialu(u, fid, SEED + 3))
                    for i, wyb in dopasuj(X, lp, ln, a.na_pozytyw, rng):
                        zs.append((u, fid, E[i], [E[j] for j in wyb]))
                        Xp.append(X[i])
                        Xd.extend(X[j] for j in wyb)
                    for j in ln:
                        pula[E[j]] = X[j]
            zestawy[s] = zs
            if zs:
                Xall = np.vstack([np.array(Xp), np.array(list(pula.values())), np.array(Xd)])
                npz, npl = len(Xp), len(pula)
                zest = [(i, np.arange(npz + npl + i * a.na_pozytyw, npz + npl + (i + 1) * a.na_pozytyw))
                        for i in range(npz)]
                rown[s] = rownowaga(Xall, list(range(npz)), list(range(npz, npz + npl)), zest, kol)

    bloki_wszystkich = defaultdict(dict)  # (schemat, metryka) → {metoda: {(u, b): v}}
    na_blok = []
    for m in metody:
        wm = {"schematy": {}}
        wiersze_s, podz = defaultdict(list), {}
        brak = []
        for u in jednostki:
            for fid, d in sorted(foldy[u].items()):
                sc = os.path.join(a.rankingi or "", m, u, f"{fid}.csv")
                try:
                    rk = dostawca(m, u, fid) if dostawca is not None else czytaj_ranking(sc)
                except FileNotFoundError:
                    brak.append(sc)
                    continue
                try:
                    P = Podzial(pop[u], d, rk, k_list, fp_list)
                except ValueError as e:
                    blad(f"{u}/{fid}: {e}")
                if d["schemat"] in Z_TESTEM:  # krzywa: tylko wartości testowe, bez tablic do permutacji
                    podz[(u, fid)] = P
                for j, (p, b, i) in enumerate(P.test):
                    x = {mm: float(P.arr[mm][i]) for mm in metryki}
                    x.update({fpn: v[j] for fpn, v in P.fp.items()})
                    wiersze_s[d["schemat"]].append({"u": u, "f": fid, "b": b, "p": p, "x": x,
                                                     "s": d["ziaren_blokow"], "w": warstwy[(u, fid, p)]})
        if brak:
            blad(f"metoda {m}: brak {len(brak)} plików rankingu, np. {brak[0]}")
        for s in schematy:
            ws = wiersze_s.get(s, [])
            if not ws:
                continue
            mx = metryki + [f"R@FP{b}" for b in fp_list]
            ent = {"wiersze": len(ws), "bloki": len({(r["u"], r["b"]) for r in ws}),
                   "jednostki": len({r["u"] for r in ws}), "opis": opis(ws, mx)}
            if s in Z_TESTEM:
                ent["test_warunkowy"] = test_warunkowy(ws, podz, metryki, a.perm, SEED)
                ent["szum_najgorszy"] = {str(f): szum_oceny(ws, podz, metryki, f, a.perm, SEED) for f in szumy}
                for mm in (glowna, "AUC"):
                    bloki_wszystkich[(s, mm)][m] = wartosci_blokow(ws, mm)
                if s in zestawy and zestawy[s]:
                    zs = [z for z in zestawy[s] if (z[0], z[1]) in podz]
                    pseudo = [{"u": u, "b": next(b for p, b, _ in podz[(u, fid)].test if p == pp)}
                              for u, fid, pp, _ in zs]
                    w = wagi(pseudo)
                    S = np.array([[podz[(u, fid)].wynik(pp), *[podz[(u, fid)].wynik(q) for q in neg]]
                                  for u, fid, pp, neg in zs])
                    c = S.shape[1] - 1
                    F = ((S[:, :, None] > S[:, None, :]).sum(2) + 0.5 * ((S[:, :, None] == S[:, None, :]).sum(2) - 1)) / c
                    obs = float(w @ F[:, 0])
                    rng = np.random.default_rng(SEED + 1)
                    pr = F[np.arange(len(zs)), rng.integers(0, c + 1, size=(a.perm, len(zs)))] @ w
                    ent["dopasowane"] = {"zestawy": len(zs), "negatywow_na_pozytyw": c, "wartosc": obs,
                                         "p_perm": (1 + int((pr >= obs - 1e-12).sum())) / (a.perm + 1),
                                         "losowo_srednio": float(pr.mean()), "rownowaga": rown[s],
                                         "rownowaga_w_progach": all(v["w_progach"] for v in rown[s].values())}
                war = {}
                for klucz in sorted({k for r in ws for k in r["w"]}):
                    for v in sorted({r["w"].get(klucz) for r in ws} - {None}):
                        sub = [r for r in ws if r["w"].get(klucz) == v]
                        war.setdefault(klucz, {})[v] = {"wiersze": len(sub),
                                                        "bloki": len({(r["u"], r["b"]) for r in sub}),
                                                        **opis(sub, metryki)}
                ent["warstwy"] = war
            if s == "krzywa":
                ent["wg_liczby_ziaren"] = {
                    str(k): {"wiersze": len(sub), "jednostki": len({r["u"] for r in sub}), **opis(sub, metryki)}
                    for k in sorted({r["s"] for r in ws}) for sub in [[r for r in ws if r["s"] == k]]}
            wm["schematy"][s] = ent
            for (u, b), v in sorted(wartosci_blokow(ws, glowna).items()):
                vauc = wartosci_blokow(ws, "AUC")[(u, b)]
                na_blok.append({"metoda": m, "schemat": s, "jednostka": u, "blok": b,
                                "aktorzy": meta[u][b]["aktorzy"], glowna: v, "AUC": vauc})

        if a.zerowe_metoda == m and "loo" in wm["schematy"]:
            wm["schematy"]["loo"]["test_pelny"] = test_pelny(a, m, jednostki, man, grafy, pop, foldy, dostawca,
                                                             wiersze_s["loo"], metryki, k_list)
        if "loo" in wm["schematy"]:
            e = wm["schematy"]["loo"]
            p_gl = e.get("test_pelny", {}).get(glowna, {}).get("p_pelne", e["test_warunkowy"][glowna]["p_warunkowe"])
            rodz = {glowna: p_gl}
            if "dopasowane" in e:
                rodz["dopasowane"] = e["dopasowane"]["p_perm"]
            wm["konfirmacyjne"] = {"p": rodz, "p_holm": dict(zip(rodz, holm(list(rodz.values())))),
                                   "test_dla_" + glowna: "pelny" if "test_pelny" in e else "warunkowy"}
        wynik["metody"][m] = wm
    wynik["porownania"] = {f"{s}|{mm}": porownania(v, a.perm, SEED + 2) for (s, mm), v in sorted(bloki_wszystkich.items())}
    if a.wyj:
        with open(a.wyj, "w", encoding="utf-8") as fh:
            json.dump(wynik, fh, ensure_ascii=False, indent=1)
    if a.na_blok:
        with open(a.na_blok, "w", encoding="utf-8", newline="") as fh:
            w = csv.DictWriter(fh, fieldnames=["metoda", "schemat", "jednostka", "blok", "aktorzy", glowna, "AUC"],
                               lineterminator="\n")
            w.writeheader()
            w.writerows(na_blok)
    wynik["na_blok"] = na_blok
    if a.cicho:
        return wynik
    print(f"jednostki {len(jednostki)}, metody {len(metody)}")
    for m in metody:
        for s, e in wynik["metody"][m]["schematy"].items():
            t = e.get("test_warunkowy", {})
            pg = f"p {t[glowna]['p_warunkowe']:.3g}" if t else ""
            pp = e.get("test_pelny", {}).get(glowna, {}).get("p_pelne")
            print(f"  {m:<12}{s:<10}bloki {e['bloki']:>3}  " +
                  "  ".join(f"{k} {e['opis'][k]:.3f}" for k in metryki) + f"  {pg}" +
                  (f"  p_pelne {pp:.3g}" if pp is not None else ""))
    return wynik


def test_pelny(a, m, jednostki, man, grafy, pop, foldy, dostawca, wiersze_loo, metryki, k_list):
    """Pełny test permutacyjny na zbiorach zerowych (metoda m w pamięci) + kontrola zgodności z plikami."""
    u0 = jednostki[0]
    f0 = sorted(f for f, d in foldy[u0].items() if d["schemat"] == "loo")[0]
    G = grafy.get(man["jednostki"][u0]["forum"])
    if G is None:
        blad("--zerowe-metoda wymaga --graf dla forów jednostek")
    d0 = foldy[u0][f0]
    r_pam = rankuj(G, m, [G.idx[p] for p in d0["seed"] if p in G.idx], ziarno_podzialu(u0, f0))
    r_plik = dostawca(m, u0, f0) if dostawca is not None else czytaj_ranking(os.path.join(a.rankingi, m, u0, f"{f0}.csv"))
    pam = {p: float(x) for p, x in zip(G.wezly, r_pam) if not np.isnan(x)}
    if set(pam) != set(r_plik) or any(abs(pam[p] - r_plik[p]) > 1e-9 * max(1.0, abs(pam[p])) for p in pam):
        blad(f"test pełny: ranking {m} z pamięci różni się od pliku {u0}/{f0} — pliki nie pochodzą z tej metody")
    obs = {mm: float(wagi(wiersze_loo) @ np.array([r["x"][mm] for r in wiersze_loo])) for mm in metryki}
    zer = {}
    for u in jednostki:
        sc = os.path.join(a.podzialy, u, "folds_zerowe.csv")
        if not os.path.exists(sc):
            blad(f"test pełny: brak {sc} (generator z --schematy …,zerowe)")
        Gu = grafy[man["jednostki"][u]["forum"]]
        indeks = {p: i for i, p in enumerate(pop[u])}
        gi = np.array([Gu.idx.get(p, -1) for p in pop[u]])
        for fid, d in czytaj_podzialy(sc).items():
            zer.setdefault(fid.split("_")[0], []).append((u, fid, d, Gu, indeks, gi))
    rozk = {mm: [] for mm in metryki}
    for rep in sorted(zer):
        wiersze = []
        for u, fid, d, Gu, indeks, gi in zer[rep]:
            sc_g = rankuj(Gu, m, [Gu.idx[p] for p in d["seed"] if p in Gu.idx], ziarno_podzialu(u, fid))
            sc_g = np.where(np.isnan(sc_g), -np.inf, sc_g)
            w_pop = np.where(gi >= 0, sc_g[np.maximum(gi, 0)], -np.inf)
            maska = np.ones(len(gi), bool)
            maska[[indeks[p] for p in d["seed"]] + [indeks[p] for p in d["wyl"] if p in indeks]] = False
            w_E = w_pop[maska]
            n = len(w_E)
            for p, b in d["test"]:
                wt = w_pop[indeks[p]]
                wy, re_ = wartosci_osoby(w_E, wt)
                x = {f"R@{k}": float(hit(k, wy, re_)) for k in k_list}
                x["AUC"] = (n - 1 - wy - re_ + 0.5 * re_) / max(n - 1, 1)
                wiersze.append({"u": u, "b": b, "x": x})
        ww = wagi(wiersze)
        for mm in metryki:
            rozk[mm].append(float(ww @ np.array([r["x"][mm] for r in wiersze])))
    R = len(zer)
    return {mm: {"wartosc": obs[mm], "zbiorow_zerowych": R,
                 "p_pelne": (1 + sum(v >= obs[mm] - 1e-12 for v in rozk[mm])) / (R + 1),
                 "losowo_srednio": float(np.mean(rozk[mm]))} for mm in metryki}


if __name__ == "__main__":
    sys.exit(main())
