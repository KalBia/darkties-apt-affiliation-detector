"""E6 przez protokół oceny v0: wstrzyknięcie struktury Conti w graf forum, a potem DOKŁADNIE ten sam tor co E2b —
generator podziałów (podzialy_buduj.py) i runner (ocena_podzialow.py), metody odniesienia z rankingi_bazowe.py.

Pytanie: gdyby Conti było na tym forum (przy danej widoczności relacji i odwzorowaniu członków na persony), czy
protokół E2b — znając tylko członków z ETYKIETAMI (pseudonimy z tabel etykiet grup ATT&CK G0102: Conti + TrickBot, które są
węzłami grafu Conti; 19 węzłów, 17 bloków-aktorów) — wykryłby ukrytego aktora? Pozostali członkowie Conti są w
populacji jako persony nieoznaczone (jak w rzeczywistości: PU, Jain i in. 2017). Różnica względem E6 z 2026-11-21:
tam ziarna stałe (4 role DOJ / losowe) i ocena na wszystkich członkach; tu „pomiń jednego aktora” na etykietach,
wynik R@k z testem warunkowym, szumem i porównaniem metod — porównywalne z E2b.

Wstrzyknięcie: funkcje z scripts/e6_conti_wstrzykniecie.py (widoczne, odwzoruj, p_rola; źródła tam): gospodarz =
główna składowa grafu odpowiedzi forum; członek → persona forum (los | aktywnosc); relacja widoczna z p = q (q*) albo
zależnie od pozycji (rp*/rm*). Scenariusze: cala (301 członków na forum) i los30 (30 losowych członków —
założenie bez źródła, jak w E6). Wybory bez źródła oznaczone w raporcie E6.

Użycie (jedno forum × jedno odwzorowanie; wynik CSV + plik porównań):
    python -I -X utf8 scripts/e6_protokol.py dane/azsecure/grafy/rutor_eve_b.csv rutor dane/conti/conti_krawedzie.csv
        dane/ziarna/ziarna_v0.csv dane/ziarna/etykiety_grupy.csv dane/conti/e6p_rutor_los.csv 30 los
        [q1.0,q0.5,q0.2] [cala,los30] [perm 2000] [zerowe 0]
Pliki pośrednie (graf z wstrzyknięciem, podziały) w katalogu tymczasowym obok wyjścia, usuwanym na końcu.
"""
import contextlib, csv, io, os, shutil, sys, tempfile, time
import networkx as nx
import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from e6_conti_wstrzykniecie import widoczne, odwzoruj, p_rola, SEED  # noqa: E402
import podzialy_buduj as PB  # noqa: E402
import rankingi_bazowe as RB  # noqa: E402
import ocena_podzialow as OP  # noqa: E402

ATTCK = "G0102"
POLA = ["forum", "odwzorowanie", "widocznosc", "scenariusz", "powt", "czlonkow_na_forum", "kraw_wew",
        "etykiet_na_forum", "jednostka", "bloki", "metoda", "R@10", "R@50", "R@200", "AUC", "p_R@50", "p_AUC",
        "szum02_R@50", "szum02_p", "osiagalne", "wiez_z_ziarnem", "p_pelne_R@50"]
POLA_POR = ["forum", "odwzorowanie", "widocznosc", "scenariusz", "powt", "a", "b", "roznica_R@50", "p_R@50",
            "roznica_AUC", "p_AUC"]


def main():
    graf_csv, forum, conti_csv, ziarna_csv, grupy_csv, wyj = sys.argv[1:7]
    R = int(sys.argv[7])
    tryb = sys.argv[8]
    wids = sys.argv[9].split(",") if len(sys.argv) > 9 else ["q1.0", "q0.5", "q0.2"]
    scen = sys.argv[10].split(",") if len(sys.argv) > 10 else ["cala", "los30"]
    nperm = int(sys.argv[11]) if len(sys.argv) > 11 else 2000
    zerowe = int(sys.argv[12]) if len(sys.argv) > 12 else 0
    # gospodarz: główna składowa (jak wczytaj_gospodarza w E6), nazwy zachowane i posortowane (deterministycznie)
    H0 = nx.Graph()
    for r in csv.DictReader(open(graf_csv, encoding="utf-8")):
        if r["zrodlo"] != r["cel"]:
            H0.add_edge(r["zrodlo"], r["cel"])
    H0 = H0.subgraph(max(nx.connected_components(H0), key=len)).copy()
    nazwy = sorted(H0.nodes)
    n0 = len(nazwy)
    kraw_h = sorted(tuple(sorted(e)) for e in H0.edges)
    kraw = [(r["u"], r["v"], int(r["waga"])) for r in csv.DictReader(open(conti_csv, encoding="utf-8"))]
    czl = sorted({u for u, v, _ in kraw} | {v for u, v, _ in kraw})
    st_conti = {}
    for u, v, _ in kraw:
        st_conti[u] = st_conti.get(u, 0) + 1
        st_conti[v] = st_conti.get(v, 0) + 1
    gr = {g["grupa_id"]: g for g in csv.DictReader(open(grupy_csv, encoding="utf-8-sig"))}
    etyk = sorted({w["nick"].lower() for w in csv.DictReader(open(ziarna_csv, encoding="utf-8-sig"))
                   if gr[w["grupa_id"]]["attck"] == ATTCK} & set(czl))
    print(f"{forum}: gospodarz {n0} węzłów, {len(kraw_h)} krawędzi; Conti {len(czl)} członków; z etykietą {len(etyk)}",
          flush=True)
    p_wid = {w: p_rola(kraw, st_conti, w[:2], float(w[2:])) for w in wids if w[:2] in ("rp", "rm")}
    host_porz = None
    if tryb == "aktywnosc":
        st_h = np.array([H0.degree(x) for x in nazwy], float)
        host_porz = np.lexsort((np.random.default_rng(SEED + 1).random(n0), -st_h))
    elif tryb != "los":
        sys.exit(f"nieznane odwzorowanie {tryb}")
    rng = np.random.default_rng(SEED + 11)
    tmp = tempfile.mkdtemp(prefix="e6p_", dir=os.path.dirname(os.path.abspath(wyj)))
    try:
        with open(wyj, "w", encoding="utf-8", newline="") as f, \
                open(wyj.replace(".csv", "_porownania.csv"), "w", encoding="utf-8", newline="") as fp:
            wr = csv.DictWriter(f, fieldnames=POLA, lineterminator="\n")
            wp = csv.DictWriter(fp, fieldnames=POLA_POR, lineterminator="\n")
            wr.writeheader()
            wp.writeheader()
            for sc in scen:
                for wid in wids:
                    t0 = time.time()
                    for r in range(R):
                        grupa_n = czl if sc == "cala" else sorted(rng.choice(czl, size=30, replace=False).tolist())
                        zb = set(grupa_n)
                        ew = [(u, v) for u, v in widoczne(kraw, wid, rng, p_wid) if u in zb and v in zb]
                        mapa = odwzoruj(grupa_n, n0, rng, tryb, st_conti, host_porz)
                        with open(f"{tmp}/graf.csv", "w", encoding="utf-8", newline="") as g:
                            w = csv.writer(g, lineterminator="\n")
                            w.writerow(["zrodlo", "cel"])
                            w.writerows(kraw_h)
                            w.writerows((nazwy[mapa[u]], nazwy[mapa[v]]) for u, v in ew)
                        na_forum = [x for x in etyk if x in zb]
                        with open(f"{tmp}/dop.csv", "w", encoding="utf-8", newline="") as g:
                            w = csv.writer(g, lineterminator="\n")
                            w.writerow(["nick", "persona", "ocena", "aktor_id"])
                            w.writerows((x, f"{forum}:{nazwy[mapa[x]]}", "wiarygodne", "") for x in na_forum)
                        baza = {"forum": forum, "odwzorowanie": tryb, "widocznosc": wid, "scenariusz": sc, "powt": r,
                                "czlonkow_na_forum": len(grupa_n), "kraw_wew": len(ew),
                                "etykiet_na_forum": len(na_forum)}
                        shutil.rmtree(f"{tmp}/p", ignore_errors=True)
                        with contextlib.redirect_stdout(io.StringIO()):
                            PB.main(["--etykiety", ziarna_csv, "--grupy", grupy_csv, "--dopasowania", f"{tmp}/dop.csv",
                                     "--populacja-graf", f"{forum}={tmp}/graf.csv", "--wyj", f"{tmp}/p",
                                     "--jednostka", "attck",
                                     "--schematy", "loo" + (",zerowe" if zerowe else ""), "--zerowe", str(zerowe)])
                        u = f"{forum}__{ATTCK}"
                        if not os.path.exists(f"{tmp}/p/{u}/folds.csv"):
                            wr.writerow({**baza, "jednostka": 0, "bloki": 0})
                            continue
                        G = RB.Graf(f"{tmp}/graf.csv", forum)
                        foldy = RB.czytaj_podzialy(f"{tmp}/p/{u}/folds.csv")

                        def dostawca(m, uu, fid, G=G, foldy=foldy):
                            z = [G.idx[p] for p in foldy[fid]["seed"] if p in G.idx]
                            s = RB.rankuj(G, m, z, RB.ziarno_podzialu(uu, fid))
                            return {p: float(x) for p, x in zip(G.wezly, s) if not np.isnan(x)}

                        W = OP.ocen(["--podzialy", f"{tmp}/p", "--metody", ",".join(RB.METODY), "--schematy", "loo",
                                     "--perm", str(nperm), "--szum", "0.2", "--cicho"]
                                    + (["--zerowe-metoda", "ppr0.5"] if zerowe else []),
                                    dostawca=dostawca, grafy={forum: G})
                        for m in RB.METODY:
                            e = W["metody"][m]["schematy"]["loo"]
                            war = e["warstwy"]
                            wiersze = e["wiersze"]
                            wr.writerow({**baza, "jednostka": 1, "bloki": e["bloki"], "metoda": m,
                                         **{k: round(e["opis"][k], 6) for k in ("R@10", "R@50", "R@200", "AUC")},
                                         "p_R@50": e["test_warunkowy"]["R@50"]["p_warunkowe"],
                                         "p_AUC": e["test_warunkowy"]["AUC"]["p_warunkowe"],
                                         "szum02_R@50": round(e["szum_najgorszy"]["0.2"]["R@50"].get("wartosc", float("nan")), 6),
                                         "szum02_p": e["szum_najgorszy"]["0.2"]["R@50"].get("p_warunkowe"),
                                         "osiagalne": round(war["osiagalna"].get("tak", {}).get("wiersze", 0) / wiersze, 4),
                                         "wiez_z_ziarnem": round(war["wiez_z_ziarnem"].get("tak", {}).get("wiersze", 0) / wiersze, 4),
                                         "p_pelne_R@50": e.get("test_pelny", {}).get("R@50", {}).get("p_pelne")})
                        por = {}
                        for kl in ("loo|R@50", "loo|AUC"):
                            for o in W["porownania"].get(kl, []):
                                por.setdefault((o["a"], o["b"]), {})[kl] = o
                        for (a_, b_), v in sorted(por.items()):
                            if "ppr0.5" not in (a_, b_):
                                continue
                            wp.writerow({**{k: baza[k] for k in ("forum", "odwzorowanie", "widocznosc", "scenariusz",
                                                                 "powt")}, "a": a_, "b": b_,
                                         "roznica_R@50": round(v["loo|R@50"]["roznica_a_minus_b"], 6),
                                         "p_R@50": v["loo|R@50"]["p_dwustronne"],
                                         "roznica_AUC": round(v["loo|AUC"]["roznica_a_minus_b"], 6),
                                         "p_AUC": v["loo|AUC"]["p_dwustronne"]})
                    f.flush()
                    fp.flush()
                    print(f"  {sc} {wid}: {R} powt., {time.time() - t0:.0f} s", flush=True)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    main()
