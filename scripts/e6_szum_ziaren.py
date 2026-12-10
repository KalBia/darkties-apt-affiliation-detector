"""E6, część 2 (DP 4.6: label-noise sensitivity) po stronie WEJŚCIA metody: część ziaren to błędne etykiety.
Raport część 2 §4. Strona oceny (błędne pozytywy) — scripts/ocena_rankingu.py --szum.

Ustawienie jak E6 (scripts/e6_conti_wstrzykniecie.py, scenariusz „cała grupa”): graf Conti wstrzyknięty w graf forum,
ziarna z grupy. Dla tych samych powtórzeń (graf, odwzorowanie, ziarna) liczony wynik bez szumu i z szumem — porównanie
sparowane.

Model szumu — źródła:
  - Huang, Li, Candan, Sapino, „Can you really trust that seed?” (ASONAM 2014; wersja rozszerzona, `[treść]` s. 1, 19–21):
    zbiór ziaren = prawdziwe pozytywy + mniejsza liczba znanych negatywów; szum 0/10/20% ziaren (tab. 3, s. 19);
    ocena: jak wysoko lądują pozostałe pozytywy. Tu: f ∈ {0,1; 0,2; 0,4} (0,4 — wrażliwość, [Predykcja]),
    r = ceil(f·k) błędnych ziaren (różne r dla danego k liczone raz).
  - DP 4.1: „the same handle is reused by different people on different forums” → błędne ziarno = persona spoza grupy.
  - SybilRank (Cao i in., NSDI 2012, `[treść]` s. 2, 4): wiele ziaren ogranicza szkodę z błędnie wybranego ziarna.
  Warianty (wybór [Predykcja]; dokładny najgorszy przypadek po wszystkich personach nieobliczalny):
    „los_na_los”   — r LOSOWYCH ziaren zastąpionych losowymi personami spoza grupy (mechanizm DP 4.1);
    „centr_na_hub” — r NAJBARDZIEJ CENTRALNYCH ziaren (stopień w grafie Conti; W4 E6: centralność niesie wynik)
                     zastąpionych losowymi HUBAMI forum spoza grupy (górny 1% stopnia).
  Test dymny (2026-11-28) pokazał, że „centr_na_hub” nie zawsze szkodzi bardziej — masa PPR z huba się rozmywa, z losowej
  persony skupia na jej sąsiadach. Najgorszy przypadek w analizie = minimum z obu wariantów (przybliżenie).
  Usunięci prawdziwi członkowie przestają być ziarnami → wchodzą do oceny jako pozytywy; wszystkie ziarna (także błędne)
  wyłączone z oceny. Metryki: scripts/ocena_rankingu.py (Uklad: remisy wg McSherry–Najork) — P@10/50/200, AP, AUC;
  p hipergeometryczne dla P@50, gdy granica nie przecina remisu.

Użycie:
    python -I -X utf8 scripts/e6_szum_ziaren.py dane/azsecure/grafy/rutor_eve_b.csv dane/conti/conti_krawedzie.csv dane/ziarna/ziarna_v0.csv dane/ziarna/conti_role_doj.txt dane/conti/e6_szum_rutor_los.csv 100 los
    (argument 7: odwzorowanie „los” albo „aktywnosc” — jak w e6_conti_wstrzykniecie.py)
"""
import csv, math, os, sys, time
import numpy as np
from scipy.stats import hypergeom

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from e6_conti_wstrzykniecie import wczytaj_gospodarza, oceny, widoczne, odwzoruj, SEED  # noqa: E402
from ocena_rankingu import Uklad  # noqa: E402

WIDOCZNOSC = ["q1.0", "q0.5", "q0.2"]
SZUM_F = [0.1, 0.2, 0.4]
HUB_FRAKCJA = 0.01
TOPK = (10, 50, 200)
METODY = ["ppr_0.5", "ppr_0.85_przez_stopien", "najkr_sciezka", "stopien", "losowy"]


def metryki(sco, pozyt):
    u = Uklad(sco, TOPK)
    pos = np.flatnonzero(pozyt)
    z = np.ones(len(pos))
    m = u.metryki(u.grupa[pos], z, u.idcg(z))
    N, k = len(sco), 50
    pv = float(hypergeom.sf(int(round(m["P@50"] * k)) - 1, N, len(pos), k)) if u.granica_czysta[k] else float("nan")
    return m, pv


def main():
    wej, conti_csv, ziarna_csv, role_txt, wyj = sys.argv[1:6]
    powt = int(sys.argv[6]) if len(sys.argv) > 6 else 100
    tryb_odwz = sys.argv[7] if len(sys.argv) > 7 else "los"
    role_doj = [x.strip().lower() for x in open(role_txt, encoding="utf-8") if x.strip()]
    G = wczytaj_gospodarza(wej)
    n0 = G.number_of_nodes()
    kraw = [(r["u"], r["v"], int(r["waga"])) for r in csv.DictReader(open(conti_csv, encoding="utf-8"))]
    czl = sorted({u for u, v, _ in kraw} | {v for u, v, _ in kraw})
    doj = sorted({r["nick"].lower() for r in csv.DictReader(open(ziarna_csv, encoding="utf-8"))
                  if "Conti" in r["grupa"]} & set(czl))
    st_conti = {}
    for u, v, _ in kraw:
        st_conti[u] = st_conti.get(u, 0) + 1
        st_conti[v] = st_conti.get(v, 0) + 1
    st_h = np.array([G.degree(i) for i in range(n0)], float)
    host_porz = None
    if tryb_odwz == "aktywnosc":
        host_porz = np.lexsort((np.random.default_rng(SEED + 1).random(n0), -st_h))
    rng = np.random.default_rng(SEED + 7)  # osobna sekwencja od E6
    zestawy = {"los5": 5, "los10": 10, "doj_role4": role_doj, "doj10": doj}
    print(f"gospodarz {n0} węzłów; Conti {len(czl)} członków; odwzorowanie {tryb_odwz}; ziarna DOJ {len(doj)}", flush=True)
    pola = ["widocznosc", "ziarna", "k", "r", "f_nominalne", "wariant", "powt", "metoda",
            "p10", "p50", "p200", "ap", "auc", "pval50", "st_bledu_sr"]
    with open(wyj, "w", encoding="utf-8", newline="") as f:
        wr = csv.DictWriter(f, fieldnames=pola)
        wr.writeheader()
        for wid in WIDOCZNOSC:
            t0 = time.time()
            for p in range(powt):
                ew = widoczne(kraw, wid, rng)
                mapa = odwzoruj(czl, n0, rng, tryb_odwz, st_conti, host_porz)
                H = G.copy()
                H.add_edges_from((mapa[u], mapa[v]) for u, v in ew)
                czlonkowie = np.zeros(n0, bool)
                czlonkowie[list(mapa.values())] = True
                poza = np.flatnonzero(~czlonkowie)
                huby = poza[np.argsort(-st_h[poza], kind="stable")[:max(1, int(HUB_FRAKCJA * n0))]]
                for nazwa, z in zestawy.items():
                    zn = list(z) if isinstance(z, list) else rng.choice(czl, size=z, replace=False).tolist()
                    k = len(zn)
                    warunki = [(0, "brak")] + [(r, w) for r in sorted({math.ceil(x * k - 1e-9) for x in SZUM_F})
                                               for w in ("los_na_los", "centr_na_hub")]
                    for r, wariant in warunki:
                        if r == 0:
                            usun, zast = [], []
                        elif wariant == "los_na_los":
                            usun = rng.choice(zn, size=r, replace=False).tolist()
                            zast = [int(x) for x in rng.choice(poza, size=r, replace=False)]
                        else:
                            usun = sorted(zn, key=lambda x: (-st_conti[x], x))[:r]
                            zast = [int(x) for x in rng.choice(huby, size=r, replace=False)]
                        ziarna = [mapa[x] for x in zn if x not in usun] + zast
                        kand = np.ones(n0, bool)
                        kand[ziarna] = False
                        pozyt = czlonkowie[kand]
                        for metoda, sco in oceny(H, ziarna, rng).items():
                            if metoda not in METODY:
                                continue
                            m, pv = metryki(sco[kand], pozyt)
                            wr.writerow({"widocznosc": wid, "ziarna": nazwa, "k": k, "r": r,
                                         "f_nominalne": round(r / k, 3), "wariant": wariant, "powt": p,
                                         "metoda": metoda, "p10": round(m["P@10"], 5), "p50": round(m["P@50"], 5),
                                         "p200": round(m["P@200"], 5), "ap": round(m["AP"], 5),
                                         "auc": round(m["AUC"], 5), "pval50": pv,
                                         "st_bledu_sr": round(float(np.mean(st_h[zast])), 1) if zast else ""})
                f.flush()
            print(f"{wid}: {time.time() - t0:.0f} s", flush=True)


if __name__ == "__main__":
    main()
