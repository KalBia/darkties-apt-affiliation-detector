"""Testy generatora podziałów (podzialy_buduj.py), metod odniesienia (rankingi_bazowe.py) i runnera
(ocena_podzialow.py) na syntetycznym świecie o znanej odpowiedzi. Uruchomienie:
    python -I -X utf8 scripts/test_podzialy.py
Wypisuje WSZYSTKO OK albo przerywa na pierwszym błędzie (AssertionError).
"""
import csv, hashlib, json, math, os, shutil, sys, tempfile
import networkx as nx
import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import podzialy_buduj as PB  # noqa: E402
import rankingi_bazowe as RB  # noqa: E402
import ocena_podzialow as OP  # noqa: E402
from ocena_rankingu import ocen  # noqa: E402

PERM = 2000


def zapisz(sc, pola, wiersze):
    with open(sc, "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(pola)
        w.writerows(wiersze)


def czytaj(sc):
    return list(csv.DictReader(open(sc, encoding="utf-8")))


def sha(sc):
    return hashlib.sha256(open(sc, "rb").read()).hexdigest()


def swiat(kat):
    """Forum f1: 400 losowych person + grupa G1 (5 bloków po regułach, gęsto połączona) i G2 (2 bloki)."""
    rng = np.random.default_rng(7)
    inne = [f"u{i:03d}" for i in range(400)]
    g1 = ["g1a", "g1b", "g2", "g3", "dup", "g6"]
    spec = ["c1", "c2", "mix", "g7", "g9"]
    wezly = inne + g1 + spec
    kraw = set()
    for i in range(len(wezly)):
        for j in range(i + 1, len(wezly)):
            p = 0.7 if (wezly[i] in g1 and wezly[j] in g1) else 0.012
            if rng.random() < p:
                kraw.add((wezly[i], wezly[j]))
    for x in spec + g1:  # każda persona etykiety ma co najmniej jedną krawędź
        kraw.add((x, inne[int(rng.integers(400))]))
    zapisz(f"{kat}/f1.csv", ["zrodlo", "cel", "waga"], [(u, v, 1) for u, v in sorted(kraw)])
    zapisz(f"{kat}/f2.csv", ["zrodlo", "cel", "waga"], [("g1x", "v1", 1), ("v1", "v2", 1)])
    P = ["nick", "grupa", "typ_grupy", "poziom", "tier", "zrodlo", "data_publiczna", "aktor_id", "grupa_id"]
    et = [("A1", "G1", "finansowa", "L3", "gold", "akt X par. 3 s. 2", "2020", "a1", "G1"),
          ("A1b", "G1", "finansowa", "L3", "gold", "akt X par. 4 s. 2", "2020", "a1", "G1"),
          ("A2", "G1", "finansowa", "L3", "gold", "akt X par. 5", "2020", "a2", "G1"),
          ("A3", "G1", "finansowa", "L3", "gold", "komunikat OFAC 2023 (j1)", "2023", "a3", "G1"),
          ("Dup", "G1", "finansowa", "L3", "gold", "skarga Y s. 9", "2021", "a4", "G1"),
          ("Dup", "G1", "finansowa", "L3", "gold", "komunikat DOJ 2020", "2020", "a5", "G1b"),
          ("A6", "G1", "finansowa", "L3", "gold", "komunikat OFAC 2023 (j1)", "2023", "a6", "G1"),
          ("A7", "G1", "finansowa", "L3", "gold", "akt Z", "2020", "a7", "G1"),
          ("A8", "G1", "finansowa", "L3", "gold", "akt Z", "2020", "a8", "G1"),
          ("A9", "G1", "finansowa", "L2", "gold", "akt Z", "2020", "a9", "G1"),
          ("Mix", "G1", "finansowa", "L3", "gold", "akt W", "2020", "x1", "G1"),
          ("Mix", "G2", "panstwowa", "L3", "gold", "akt V", "2020", "y1", "G2"),
          ("C1", "G2", "panstwowa", "L3", "gold", "komunikat DOJ 2019", "2019", "c1", "G2"),
          ("C2", "G2", "panstwowa", "L3", "gold", "komunikat DOJ 2018", "2018", "c2", "G2")]
    zapisz(f"{kat}/et.csv", P, et)
    # G1b: druga grupa_id z tym samym ATT&CK co G1 (jak conti_trickbot / trickbot)
    zapisz(f"{kat}/gr.csv", ["grupa_id", "nazwa", "typ", "attck", "uwagi"],
           [("G1", "G1", "finansowa", "G9001", ""), ("G1b", "G1b", "finansowa", "G9001", ""),
            ("G2", "G2", "panstwowa", "", "")])
    dop = [("A1", "f1:g1a", "wiarygodne", ""), ("A1b", "f1:g1b", "wiarygodne", ""),
           ("A1", "f2:g1x", "wiarygodne", ""), ("A2", "f1:g2", "wiarygodne", ""),
           ("A3", "f1:g3", "wiarygodne", ""), ("Dup", "f1:dup", "wiarygodne", ""),
           ("A6", "f1:g6", "wiarygodne", ""), ("A7", "f1:g7", "mozliwe", ""),
           ("A8", "f1:u005", "wykluczone", ""), ("A9", "f1:g9", "wiarygodne", ""),
           ("Mix", "f1:mix", "wiarygodne", ""), ("C1", "f1:c1", "wiarygodne", ""),
           ("C2", "f1:c2", "wiarygodne", "")]
    zapisz(f"{kat}/dop.csv", ["nick", "persona", "ocena", "aktor_id"], dop)
    G = nx.Graph()
    G.add_edges_from((f"f1:{u}", f"f1:{v}") for u, v in kraw)
    zapisz(f"{kat}/cechy.csv", ["persona", "postow", "staz"],
           [(p, 3 * G.degree(p) + int(rng.integers(5)), int(rng.integers(30, 3000))) for p in sorted(G.nodes)])
    return G


def generuj(kat, wyj, *extra):
    return PB.main(["--etykiety", f"{kat}/et.csv", "--grupy", f"{kat}/gr.csv", "--dopasowania", f"{kat}/dop.csv",
                    "--populacja-graf", f"f1={kat}/f1.csv", "--populacja-graf", f"f2={kat}/f2.csv",
                    "--wyj", wyj, "--zerowe", "20", *extra])


def kod(fun, *args):
    try:
        return fun(*args)
    except SystemExit as e:
        return e.code


def t_generator(kat):
    assert generuj(kat, f"{kat}/p") == 0
    man = json.load(open(f"{kat}/p/manifest.json", encoding="utf-8"))
    assert set(man["jednostki"]) == {"f1__G1", "f1__G2"}, man["jednostki"].keys()
    odrz = {o["jednostka"]: o for o in man["odrzucone"]}
    assert "f2__G1" in odrz and "bloków 1" in odrz["f2__G1"]["powod"]
    j = man["jednostki"]["f1__G1"]
    # bloki: a1 (2 persony), a2, a3, a4+a5 (wspólny nick; a5 ma etykietę w G1b), a6 → przy jednostce grupa_id
    # blok dup jest NIEJEDNOZNACZNY (a5 nie ma G1) — zostają 4 bloki
    assert j["bloki"] == 4 and ["a4", "a5"] in j["bloki_niejednoznaczne"] and ["x1", "y1"] in j["bloki_niejednoznaczne"]
    bl = czytaj(f"{kat}/p/f1__G1/bloki.csv")
    assert {w["persona"] for w in bl} == {"f1:g1a", "f1:g1b", "f1:g2", "f1:g3", "f1:g6"}
    assert len({w["blok"] for w in bl if w["persona"] in ("f1:g1a", "f1:g1b")}) == 1  # jeden aktor = jeden blok
    fo = czytaj(f"{kat}/p/f1__G1/folds.csv")
    loo = [w for w in fo if w["schemat"] == "loo"]
    wyl = {w["persona"] for w in loo if w["rola"] == "wylaczona" and w["fold_id"] == "loo_b01"}
    assert wyl == {"f1:c1", "f1:c2", "f1:mix", "f1:g7", "f1:g9", "f1:dup"}, wyl  # u005 („wykluczone”) to zwykła persona
    test_raz = {}
    for w in loo:
        if w["rola"] == "test":
            test_raz.setdefault(w["blok"], set()).add(w["fold_id"])
    assert all(len(v) == 1 for v in test_raz.values()) and len(test_raz) == 4
    # krzywa: m = 4 → s = 1, 2; C(3,1) + C(3,2) = 6 podziałów na blok
    assert j["podzialy"]["krzywa"] == 24 and j["podzialy"]["dowod"] == 1 and "blok" not in j["podzialy"]
    dw = [w for w in fo if w["schemat"] == "dowod"]
    assert {w["persona"] for w in dw if w["rola"] == "seed"} == {"f1:g1a", "f1:g1b", "f1:g2"}
    assert {w["persona"] for w in dw if w["rola"] == "test"} == {"f1:g3", "f1:g6"}
    assert j["podzialy"]["dokument"] == 2  # {a1, a2} (akt X) i {a3, a6} (OFAC j1)
    zer = czytaj(f"{kat}/p/f1__G1/folds_zerowe.csv")
    assert len({w["fold_id"] for w in zer}) == 20 * 4
    zbiory = [{w["persona"] for w in zer if w["fold_id"].startswith(f"zer{r:04d}_") and w["rola"] == "test"}
              for r in (1, 2)]
    oznacz = {"f1:g1a", "f1:g1b", "f1:g2", "f1:g3", "f1:g6", "f1:c1", "f1:c2", "f1:mix", "f1:g7", "f1:g9", "f1:dup"}
    assert zbiory[0] != zbiory[1] and not (zbiory[0] & oznacz)
    # jednostka po ATT&CK: G1 i G1b = G9001 → blok dup wraca (5 bloków); G2 bez attck → klucz G2
    assert generuj(kat, f"{kat}/pa", "--jednostka", "attck", "--schematy", "loo") == 0
    ma = json.load(open(f"{kat}/pa/manifest.json", encoding="utf-8"))
    assert set(ma["jednostki"]) == {"f1__G9001", "f1__G2"} and ma["jednostki"]["f1__G9001"]["bloki"] == 5
    bla = czytaj(f"{kat}/pa/f1__G9001/bloki.csv")
    assert [w["aktorzy"] for w in bla if w["persona"] == "f1:dup"] == ["a4|a5"]
    print("t_generator OK")


def t_kategorie(kat):
    """D15: kategoria `poza` pomijana, `wspolpraca` = L2; jednostka `klasa`; schemat `grupa` (pomiń jedną grupę)."""
    POLA_G = ["grupa_id", "nazwa", "typ", "kategoria", "attck", "uwagi"]

    def gen(kat_g2, dop, wyj, *extra):
        zapisz(f"{kat}/gr_kat.csv", POLA_G, [("G1", "G1", "finansowa", "apt", "G9001", ""),
                                            ("G1b", "G1b", "finansowa", "apt", "G9001", ""),
                                            ("G2", "G2", "panstwowa", kat_g2, "", "")])
        return PB.main(["--etykiety", f"{kat}/et.csv", "--grupy", f"{kat}/gr_kat.csv", "--dopasowania", dop,
                        "--populacja-graf", f"f1={kat}/f1.csv", "--wyj", f"{kat}/{wyj}", "--zerowe", "0", *extra])

    man = lambda wyj: json.load(open(f"{kat}/{wyj}/manifest.json", encoding="utf-8"))
    # 1. G2 „poza” → brak jednostki G2; jej persony nadal wyłączone (nie negatywy)
    assert gen("poza", f"{kat}/dop.csv", "k1", "--schematy", "loo") == 0
    assert set(man("k1")["jednostki"]) == {"f1__G1"}
    fo = czytaj(f"{kat}/k1/f1__G1/folds.csv")
    assert {"f1:c1", "f1:c2"} <= {w["persona"] for w in fo if w["fold_id"] == "loo_b01" and w["rola"] == "wylaczona"}
    # 2. G2 „wspolpraca” = L2: przy --poziomy L3 nie wchodzi, przy L2,L3 wchodzi (c1, c2; mix niejednoznaczny)
    assert gen("wspolpraca", f"{kat}/dop.csv", "k2", "--schematy", "loo") == 0
    assert set(man("k2")["jednostki"]) == {"f1__G1"}
    assert gen("wspolpraca", f"{kat}/dop.csv", "k3", "--schematy", "loo", "--poziomy", "L2,L3") == 0
    j = man("k3")["jednostki"]
    assert set(j) == {"f1__G1", "f1__G2"} and j["f1__G2"]["bloki"] == 2 and j["f1__G1"]["bloki"] == 5  # + a9 (L2)
    # 3. jednostka „klasa”: G1, G1b i G2 razem; dup (a4 G1 + a5 G1b) i mix (x1 G1 + y1 G2) to zwykłe bloki
    assert gen("wspolpraca", f"{kat}/dop.csv", "k4", "--jednostka", "klasa", "--poziomy", "L2,L3",
               "--schematy", "loo,grupa") == 0
    j = man("k4")["jednostki"]["f1__klasa"]
    assert j["bloki"] == 9 and j["grupy_blokow"] == ["G1", "G1b", "G2"], j
    assert j["podzialy"]["grupa"] == 0  # mix łączy G1 i G2 → jeden superblok → brak podziału bez przecieku
    bl = czytaj(f"{kat}/k4/f1__klasa/bloki.csv")
    assert {w["grupy"] for w in bl if w["persona"] == "f1:mix"} == {"G1|G2"}
    # 4. bez aktora łączącego grupy → 2 superbloki: {G1, G1b} i {G2}
    zapisz(f"{kat}/dop_bez_mix.csv", ["nick", "persona", "ocena", "aktor_id"],
           [r for r in csv.reader(open(f"{kat}/dop.csv", encoding="utf-8")) if r[0] not in ("nick", "Mix")])
    assert gen("wspolpraca", f"{kat}/dop_bez_mix.csv", "k5", "--jednostka", "klasa", "--poziomy", "L2,L3",
               "--schematy", "loo,grupa") == 0
    j = man("k5")["jednostki"]["f1__klasa"]
    assert j["bloki"] == 8 and j["podzialy"]["grupa"] == 2
    fo = czytaj(f"{kat}/k5/f1__klasa/folds.csv")
    gr_f = {}
    for w in fo:
        if w["schemat"] == "grupa":
            gr_f.setdefault(w["fold_id"], {}).setdefault(w["rola"], set()).add(w["persona"])
    test_g2 = [d for d in gr_f.values() if d.get("test") == {"f1:c1", "f1:c2"}]
    assert len(test_g2) == 1 and test_g2[0]["seed"] == {"f1:g1a", "f1:g1b", "f1:g2", "f1:g3", "f1:dup", "f1:g6",
                                                         "f1:g9"}, test_g2
    # 5. zła kategoria → kod 2
    assert kod(gen, "nieznana", f"{kat}/dop.csv", "k6") == 2
    print("t_kategorie OK")


def t_deterministyczny(kat):
    assert generuj(kat, f"{kat}/p2") == 0
    for f in ["folds.csv", "folds_zerowe.csv", "population.csv", "bloki.csv"]:
        assert sha(f"{kat}/p/f1__G1/{f}") == sha(f"{kat}/p2/f1__G1/{f}"), f
    assert generuj(kat, f"{kat}/p3", "--seed", "1") == 0
    assert sha(f"{kat}/p/f1__G1/folds_zerowe.csv") != sha(f"{kat}/p3/f1__G1/folds_zerowe.csv")
    print("t_deterministyczny OK")


def t_walidacja_zawodzi(kat):
    fo = czytaj(f"{kat}/p/f1__G1/folds.csv")
    bloki = sorted({w["blok"] for w in fo if w["blok"]})
    PB.waliduj(fo, bloki)
    zle = [dict(w) for w in fo]
    for w in zle:  # przeciek: persona bloku-ziarna w teście tego samego podziału
        if w["fold_id"] == "loo_b01" and w["rola"] == "seed":
            w["rola"] = "test"
            break
    for przyp in (zle, [w for w in fo if w["fold_id"] != "loo_b02"]):
        try:
            PB.waliduj(przyp, bloki)
            raise AssertionError("walidacja nie wykryła błędu")
        except PB.BladWalidacji:
            pass
    shutil.copy(f"{kat}/dop.csv", f"{kat}/dop_ok.csv")
    with open(f"{kat}/dop.csv", "a", encoding="utf-8") as f:
        f.write("Literowka,f1:u001,wiarygodne,\n")
    assert kod(generuj, kat, f"{kat}/pz") == 2
    shutil.copy(f"{kat}/dop_ok.csv", f"{kat}/dop.csv")
    print("t_walidacja_zawodzi OK")


def t_bazowe(kat, Gnx):
    G = RB.Graf(f"{kat}/f1.csv", "f1")
    z = [G.idx["f1:g1a"], G.idx["f1:g3"]]
    for a in (0.5, 0.85):
        pr = nx.pagerank(Gnx, alpha=a, personalization={G.wezly[i]: 1 for i in z}, tol=1e-12, max_iter=10000)
        moj = RB.rankuj(G, f"ppr{a}", z, 0)
        assert max(abs(pr[p] - moj[G.idx[p]]) for p in Gnx.nodes) < 1e-9
    d = nx.multi_source_dijkstra_path_length(Gnx, [G.wezly[i] for i in z])
    sp = RB.rankuj(G, "najkrotsza", z, 0)
    assert all((np.isnan(sp[G.idx[p]]) if p not in d else sp[G.idx[p]] == -d[p]) for p in Gnx.nodes)
    cn = {p: 0 for p in Gnx.nodes}
    for s in z:
        for w in Gnx[G.wezly[s]]:
            for v in Gnx[w]:
                cn[v] += 1
    ws = RB.rankuj(G, "wspolni", z, 0)
    assert all(ws[G.idx[p]] == cn[p] for p in Gnx.nodes)
    assert np.array_equal(RB.rankuj(G, "losowa", z, 5), RB.rankuj(G, "losowa", [], 5))
    print("t_bazowe OK (PPR = networkx do 1e-9; najkrótsza ścieżka i wspólni sąsiedzi = przegląd jawny)")


def idealna(kat, podz, wyj):
    """Ranking „wyrocznia”: persony testowe podziału na górze — do sprawdzenia R@k = 1."""
    man = json.load(open(f"{podz}/manifest.json", encoding="utf-8"))
    for u in man["jednostki"]:
        os.makedirs(f"{wyj}/idealna/{u}", exist_ok=True)
        pop = [w["persona"] for w in czytaj(f"{podz}/{u}/population.csv")]
        for fid, d in RB.czytaj_podzialy(f"{podz}/{u}/folds.csv").items():
            t = {p for p, _ in d["test"]}
            zapisz(f"{wyj}/idealna/{u}/{fid}.csv", ["persona", "wynik"],
                   [(p, 1.0 if p in t else 0.0) for p in pop])


def ocena(kat, *extra):
    return OP.main(["--podzialy", f"{kat}/p", "--rankingi", f"{kat}/r", "--wyj", f"{kat}/w.json",
                    "--perm", str(PERM), "--graf", f"f1={kat}/f1.csv", *extra])


def t_runner(kat):
    assert RB.main(["--podzialy", f"{kat}/p", "--graf", f"f1={kat}/f1.csv", "--wyj", f"{kat}/r"]) == 0
    idealna(kat, f"{kat}/p", f"{kat}/r")
    assert ocena(kat, "--cechy", f"{kat}/cechy.csv", "--zerowe-metoda", "ppr0.5", "--na-blok", f"{kat}/nb.csv") == 0
    W = json.load(open(f"{kat}/w.json", encoding="utf-8"))
    ide = W["metody"]["idealna"]["schematy"]["loo"]
    assert all(abs(ide["opis"][m] - 1) < 1e-12 for m in ("R@10", "R@50", "R@200"))
    # AUC: dwie persony aktora a1 remisują i liczą się wzajemnie jak negatywy (przybliżenie rzędu 1/N, docstring)
    assert 0.998 < ide["opis"]["AUC"] < 1
    assert ide["test_warunkowy"]["R@10"]["p_warunkowe"] < 0.01
    assert ide["dopasowane"]["wartosc"] == 1.0 and ide["dopasowane"]["zestawy"] == 5 + 2
    # szum f = 0,2: po 1 najlepszym bloku z każdej jednostki (ceil(0,2·4) = ceil(0,2·2) = 1)
    sz = ide["szum_najgorszy"]["0.2"]["R@50"]
    assert sz["usuniete_bloki"] == 2 and sz["bloki_przed"] == 6
    los = W["metody"]["losowa"]["schematy"]["loo"]["test_warunkowy"]["R@50"]
    assert 0.08 < los["losowo_srednio"] < 0.16, los  # ≈ 50 / ok. 400 person populacji ocenianej
    ppr = W["metody"]["ppr0.5"]["schematy"]["loo"]
    assert ppr["test_pelny"]["R@50"]["zbiorow_zerowych"] == 20
    assert ppr["opis"]["R@50"] > los["wartosc"]
    assert W["metody"]["ppr0.5"]["konfirmacyjne"]["test_dla_R@50"] == "pelny"
    assert ppr["szum_najgorszy"]["0.2"]["R@50"]["wartosc"] <= ppr["opis"]["R@50"] + 1e-12
    assert set(ppr["warstwy"]) == {"tier", "centralnosc_ziaren", "osiagalna", "wiez_z_ziarnem"}
    kr = W["metody"]["ppr0.5"]["schematy"]["krzywa"]["wg_liczby_ziaren"]
    assert set(kr) == {"1", "2"}
    nb = czytaj(f"{kat}/nb.csv")
    # porównanie sparowane: p Monte Carlo runnera = dokładne p z pełnego przeglądu 2^6 układów znaków
    for mm in ("R@50", "AUC"):
        o = {(x["a"], x["b"]): x for x in W["porownania"][f"loo|{mm}"]}[("idealna", "losowa")]
        v = {(w["metoda"], w["jednostka"], w["blok"]): float(w[mm]) for w in nb if w["schemat"] == "loo"}
        kl = sorted({(u, b) for _, u, b in v})
        Bu = {u: sum(1 for uu, _ in kl if uu == u) for u, _ in kl}
        wg = np.array([1 / len(Bu) / Bu[u] for u, _ in kl])
        d = np.array([v[("idealna", u, b)] - v[("losowa", u, b)] for u, b in kl])
        znaki = np.array(list(np.ndindex(*(2,) * len(kl)))) * 2 - 1
        p_dok = float((np.abs(znaki * d @ wg) >= abs(wg @ d) - 1e-12).mean())
        assert abs(o["roznica_a_minus_b"] - wg @ d) < 1e-12
        assert abs(o["p_dwustronne"] - p_dok) < 4 * math.sqrt(p_dok * (1 - p_dok) / PERM) + 2 / PERM, (mm, o, p_dok)
        assert o["p_holm"] >= o["p_dwustronne"]
    assert {w["aktorzy"] for w in nb if w["schemat"] == "loo" and w["jednostka"] == "f1__G1"} == {"a1", "a2", "a3", "a6"}
    print("t_runner OK")


def t_zgodnosc_z_ocena_rankingu(kat):
    """Podział z jedną personą testową: R@k = P@k·k z ocena_rankingu, AUC identyczne (niezależna implementacja)."""
    d = RB.czytaj_podzialy(f"{kat}/p/f1__G1/folds.csv", {"loo"})
    fid = next(f for f, v in d.items() if len(v["test"]) == 1)
    pop = [w["persona"] for w in czytaj(f"{kat}/p/f1__G1/population.csv")]
    for m in ("ppr0.5", "stopien", "najkrotsza"):
        rk = OP.czytaj_ranking(f"{kat}/r/{m}/f1__G1/{fid}.csv")
        P = OP.Podzial(pop, d[fid], rk, [10, 50, 200], [])
        E = [p for p in pop if p not in set(d[fid]["seed"]) and p not in d[fid]["wyl"]]
        t = d[fid]["test"][0][0]
        o = ocen(np.array([rk.get(p, -np.inf) for p in E]), np.array([1.0 if p == t else 0.0 for p in E]),
                 [10, 50, 200], nperm=10)["metryki"]
        i = P.test[0][2]
        for k in (10, 50, 200):
            assert abs(P.arr[f"R@{k}"][i] - o[f"P@{k}"]["wartosc"] * k) < 1e-12
        assert abs(P.arr["AUC"][i] - o["AUC"]["wartosc"]) < 1e-12
    print("t_zgodnosc_z_ocena_rankingu OK")


def t_liczenie_vs_sortowanie():
    """Dwie drogi liczenia (sortowanie w Podzial — test warunkowy; zliczanie — test pełny) muszą się zgadzać przy
    remisach; mutacja zliczania (>= zamiast >) musi zostać wykryta."""
    rng = np.random.default_rng(3)
    pop = [f"f:p{i}" for i in range(300)]
    rk = {p: float(rng.integers(0, 12)) for p in pop[:250]}  # dużo remisów + 50 bez wyniku
    d = {"seed": ["f:p0"], "test": [("f:p5", "b1"), ("f:p260", "b2")], "wyl": {"f:p7"}, "ziaren_blokow": 1}
    P = OP.Podzial(pop, d, rk, [10, 50, 200], [])
    E = [p for p in pop if p not in ("f:p0", "f:p7")]
    w_E = np.array([rk.get(p, -np.inf) for p in E])
    zle = 0
    for i, p in enumerate(E):
        wy, re_ = OP.wartosci_osoby(w_E, w_E[i])
        for k in (10, 50, 200):
            assert abs(OP.hit(k, wy, re_) - P.arr[f"R@{k}"][i]) < 1e-12
        wy2 = int((w_E >= w_E[i]).sum()) - 1
        zle += any(abs(OP.hit(k, wy2, re_) - P.arr[f"R@{k}"][i]) > 1e-12 for k in (10, 50, 200))
    assert zle > 0
    print("t_liczenie_vs_sortowanie OK (mutacja wykryta)")


def t_bledy_runnera(kat):
    sc = f"{kat}/r/stopien/f1__G1/loo_b02.csv"
    shutil.move(sc, sc + ".bak")
    assert kod(ocena, kat, "--metody", "stopien") == 2
    shutil.move(sc + ".bak", sc)
    sc = f"{kat}/r/ppr0.5/f1__G1/loo_b01.csv"
    shutil.copy(sc, sc + ".bak")
    wiersze = czytaj(sc)
    wiersze[0]["wynik"] = str(float(wiersze[0]["wynik"]) * 1.01 + 1e-6)
    zapisz(sc, ["persona", "wynik"], [(w["persona"], w["wynik"]) for w in wiersze])
    assert kod(ocena, kat, "--metody", "ppr0.5", "--zerowe-metoda", "ppr0.5", "--schematy", "loo") == 2
    shutil.move(sc + ".bak", sc)
    print("t_bledy_runnera OK (brak pliku i niezgodny ranking → kod 2)")


def t_dostawca_w_pamieci(kat):
    """Ocena z rankingami liczonymi w pamięci (tor E6, e6_protokol.py) = ocena z plików (tor E2b)."""
    G = RB.Graf(f"{kat}/f1.csv", "f1")
    fo = {u: RB.czytaj_podzialy(f"{kat}/p/{u}/folds.csv") for u in ("f1__G1", "f1__G2")}

    def dostawca(m, u, fid):
        z = [G.idx[p] for p in fo[u][fid]["seed"] if p in G.idx]
        s = RB.rankuj(G, m, z, RB.ziarno_podzialu(u, fid))
        return {p: float(x) for p, x in zip(G.wezly, s) if not np.isnan(x)}

    arg = ["--podzialy", f"{kat}/p", "--metody", "ppr0.5,najkrotsza", "--schematy", "loo,dokument", "--perm", "500",
           "--cicho", "--zerowe-metoda", "ppr0.5"]
    A = OP.ocen(arg + ["--rankingi", f"{kat}/r", "--graf", f"f1={kat}/f1.csv"])
    B = OP.ocen(arg, dostawca=dostawca, grafy={"f1": G})
    for m in ("ppr0.5", "najkrotsza"):
        for s in ("loo", "dokument"):
            a, b = A["metody"][m]["schematy"][s], B["metody"][m]["schematy"][s]
            assert a["opis"] == b["opis"] and a["test_warunkowy"] == b["test_warunkowy"], (m, s)
    assert A["metody"]["ppr0.5"]["schematy"]["loo"]["test_pelny"] == B["metody"]["ppr0.5"]["schematy"]["loo"]["test_pelny"]
    assert A["porownania"] == B["porownania"]
    print("t_dostawca_w_pamieci OK (tor E6 = tor E2b)")


def t_brak_jednostek(kat):
    assert generuj(kat, f"{kat}/p0", "--min-blokow", "10") == 0
    assert OP.main(["--podzialy", f"{kat}/p0", "--rankingi", f"{kat}/r", "--wyj", f"{kat}/w0.json"]) == 0
    assert "uwaga" in json.load(open(f"{kat}/w0.json", encoding="utf-8"))
    print("t_brak_jednostek OK")


def main():
    kat = tempfile.mkdtemp(prefix="test_podzialy_")
    try:
        Gnx = swiat(kat)
        t_generator(kat)
        t_kategorie(kat)
        t_deterministyczny(kat)
        t_walidacja_zawodzi(kat)
        t_bazowe(kat, Gnx)
        t_runner(kat)
        t_zgodnosc_z_ocena_rankingu(kat)
        t_liczenie_vs_sortowanie()
        t_bledy_runnera(kat)
        t_dostawca_w_pamieci(kat)
        t_brak_jednostek(kat)
    finally:
        shutil.rmtree(kat, ignore_errors=True)
    print("WSZYSTKO OK")


if __name__ == "__main__":
    main()
