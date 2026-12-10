"""E6 (Design Proposal 4.6): półsyntetyczne wstrzyknięcie PRAWDZIWEJ struktury komunikacji grupy (Conti) w graf
forum — rozszerzenie W1.3/W1.4 (scripts/w13_wstrzykiwanie.py, tryb „osadzony”). Metoda: docs/feasibility_tests_2026-11.md.

Źródła: struktura grupy — graf Manatova, McGrath, Camp (J. Cybersecurity 2026, tyag014), zweryfikowany i odbudowany
przez scripts/conti_struktura.py; osadzenie wśród istniejących person (planted partition) i zmiana gęstości
wewnętrznej (p_in) — Kloumann, Ugander, Kleinberg (arXiv:1607.03483); powtórzenia, AUC — SybilRank (NSDI 2012, §6.1);
PPR / stopień — SybilRank §4.3; baseline'y, precyzja w top-k (10, 50, 200), test permutacyjny — DP 4.4.1, 4.2.2.

Użycie:
    python -I -X utf8 scripts/e6_conti_wstrzykniecie.py dane/azsecure/grafy/rutor_eve_b.csv dane/conti/conti_krawedzie.csv dane/ziarna/ziarna_v0.csv dane/ziarna/conti_role_doj.txt dane/conti/e6_rutor.csv

conti_role_doj.txt — plik ręczny (w repozytorium: inputs/): pseudonimy z rolami nazwanymi w komunikacie DOJ 2023-09-07,
jeden w wierszu (ziarna „doj_role4”).
Wybory bez źródła (oznaczone w raporcie): odwzorowanie członków na losowe persony forum; poziomy widoczności
relacji na forum (WIDOCZNOSC); scenariusz „30 członków na forum”.

Warianty odporności (wrażliwość wniosku na dwa założenia bez źródła; raport część 2 §3) — opcjonalne argumenty 7 i 8;
bez nich wynik identyczny jak dotąd:
    python -I -X utf8 scripts/e6_conti_wstrzykniecie.py <gospodarz> <krawędzie> <ziarna> <role> <wyjście> 100 aktywnosc
    python -I -X utf8 scripts/e6_conti_wstrzykniecie.py <gospodarz> <krawędzie> <ziarna> <role> <wyjście> 100 los rp0.5,rp0.2,rp0.1,rm0.5,rm0.2,rm0.1
  argument 7 — odwzorowanie członków na persony forum: „los” (domyślnie) albo „aktywnosc”: losowanie warstwowe po
    kwantylach stopnia — członek o i-tym największym stopniu w grafie Conti (z s członków) trafia na losową personę
    z i-tego przedziału kwantylowego stopnia forum (huby grupy → aktywne persony forum) [Predykcja: kierunek
    zgodny z DP 2.2 — eksperci jako liderzy społeczności (Biswas i in.) — ale bez pomiaru dla APT].
  argument 8 — lista widoczności; oprócz q*/w* także rp<q> / rm<q>: widoczność zależna od pozycji w grupie,
    p_e = min(1, c·w_e), w_e = sqrt(st_u·st_v) (rp — więzi centralnych członków widoczne częściej) albo 1/w_e
    (rm — rzadziej), c dobrane bisekcją tak, by średnio p_e = q (ta sama oczekiwana liczba więzi co q<q>).
    Stopień w pełnym grafie Conti jako przybliżenie roli [Predykcja]; klastry GMM z pracy Manatova i in. 2026
    (graph_clusters.graphml) — dopiero po lekturze pełnego tekstu (nazwy klastrów niepotwierdzone poza „Managers”).
"""
import csv, sys, time
import networkx as nx
import numpy as np
from scipy.stats import hypergeom, rankdata

WIDOCZNOSC = ["q1.0", "q0.5", "q0.2", "q0.1", "w5", "w20"]  # q = losowe zachowanie krawędzi; w = próg wagi
ALFY = [0.5, 0.85, 0.95]
POWT = 100  # SybilRank §6.1: 100 powtórzeń na scenariusz
SEED = 2026
TOPK = [10, 50, 200]


def wczytaj_gospodarza(sciezka):  # jak w w13_wstrzykiwanie.py
    G = nx.Graph()
    with open(sciezka, encoding="utf-8") as f:
        for r in csv.DictReader(f):
            G.add_edge(r["zrodlo"], r["cel"])
    G = G.subgraph(max(nx.connected_components(G), key=len)).copy()
    return nx.convert_node_labels_to_integers(G)


def oceny(H, ziarna, rng):  # jak w w13_wstrzykiwanie.py
    n = H.number_of_nodes()
    wyniki = {}
    pers = {z: 1.0 for z in ziarna}
    for a in ALFY:
        pr = nx.pagerank(H, alpha=a, personalization=pers, tol=1e-8)
        wyniki[f"ppr_{a}"] = np.array([pr[i] for i in range(n)])
        if a == 0.85:
            wyniki["ppr_0.85_przez_stopien"] = np.array([pr[i] / max(H.degree(i), 1) for i in range(n)])
    dist = nx.multi_source_dijkstra_path_length(H, ziarna)
    wyniki["najkr_sciezka"] = np.array([-dist.get(i, 1e9) for i in range(n)], dtype=float)
    cn = np.zeros(n)
    for z in ziarna:
        for w in H[z]:
            for v in H[w]:
                cn[v] += 1
    wyniki["wspolni_sasiedzi"] = cn
    wyniki["stopien"] = np.array([H.degree(i) for i in range(n)], dtype=float)
    wyniki["losowy"] = rng.random(n)
    return wyniki


def p_rola(kraw, st, tryb, q):
    """Prawdopodobieństwa widoczności zależne od pozycji końców krawędzi, średnio = q (bisekcja po c)."""
    w = np.array([np.sqrt(st[u] * st[v]) for u, v, _ in kraw], float)
    if tryb == "rm":
        w = 1.0 / w
    lo, hi = 0.0, 1.0 / w.min()
    for _ in range(100):
        c = (lo + hi) / 2
        if np.minimum(1.0, c * w).mean() < q:
            lo = c
        else:
            hi = c
    return np.minimum(1.0, (lo + hi) / 2 * w)


def widoczne(kraw, wid, rng, p_wid=None):
    if wid.startswith("q"):
        q = float(wid[1:])
        return [(u, v) for u, v, _ in kraw if rng.random() < q]
    if wid[:2] in ("rp", "rm"):
        zost = rng.random(len(kraw)) < p_wid[wid]
        return [(u, v) for (u, v, _), z in zip(kraw, zost) if z]
    prog = int(wid[1:])
    return [(u, v) for u, v, w in kraw if w >= prog]


def odwzoruj(grupa_n, n0, rng, tryb, st_conti, host_porz):
    if tryb == "los":
        return dict(zip(grupa_n, (int(x) for x in rng.choice(n0, size=len(grupa_n), replace=False))))
    # „aktywnosc”: i-ty członek (malejąco po stopniu w Conti, remisy losowo) → losowa persona z i-tego przedziału
    # kwantylowego stopnia forum (host_porz: persony malejąco po stopniu)
    s = len(grupa_n)
    los = rng.random(s)
    porz = sorted(range(s), key=lambda i: (-st_conti[grupa_n[i]], los[i]))
    granice = np.linspace(0, n0, s + 1).astype(int)
    return {grupa_n[i]: int(host_porz[rng.integers(granice[j], max(granice[j + 1], granice[j] + 1))])
            for j, i in enumerate(porz)}


def main():
    global POWT, WIDOCZNOSC
    wej, conti_csv, ziarna_csv, role_txt, wyj = sys.argv[1:6]
    if len(sys.argv) > 6:  # opcjonalnie liczba powtórzeń (np. 2 do testu dymnego)
        POWT = int(sys.argv[6])
    tryb_odwz = sys.argv[7] if len(sys.argv) > 7 else "los"
    if tryb_odwz not in ("los", "aktywnosc"):
        sys.exit(f"nieznane odwzorowanie: {tryb_odwz}")
    if len(sys.argv) > 8:
        WIDOCZNOSC = sys.argv[8].split(",")
    # pseudonimy z rolami nazwanymi w komunikacie DOJ 2023-09-07 — plik ręczny z inputs/ (jeden nick w wierszu)
    role_doj = [x.strip().lower() for x in open(role_txt, encoding="utf-8") if x.strip()]
    G =wczytaj_gospodarza(wej)
    n0 = G.number_of_nodes()
    kraw = [(r["u"], r["v"], int(r["waga"])) for r in csv.DictReader(open(conti_csv, encoding="utf-8"))]
    czl = sorted({u for u, v, _ in kraw} | {v for u, v, _ in kraw})
    doj = sorted({r["nick"].lower() for r in csv.DictReader(open(ziarna_csv, encoding="utf-8"))
                  if "Conti" in r["grupa"]} & set(czl))
    print(f"gospodarz: {n0} węzłów, {G.number_of_edges()} krawędzi; Conti: {len(czl)} członków, {len(kraw)} krawędzi; "
          f"ziarna DOJ w grafie: {len(doj)} {doj}", flush=True)
    rng = np.random.default_rng(SEED)
    scen = {"cala": {"los1": 1, "los5": 5, "los10": 10, "doj_role4": role_doj, "doj10": doj},
            "los30": {"los1": 1, "los3": 3, "los5": 5}}
    st_conti = {}  # stopień w pełnym grafie Conti (przed ograniczeniem widoczności) — do analizy jakości ziaren
    for u, v, _ in kraw:
        st_conti[u] = st_conti.get(u, 0) + 1
        st_conti[v] = st_conti.get(v, 0) + 1
    p_wid = {wid: p_rola(kraw, st_conti, wid[:2], float(wid[2:])) for wid in WIDOCZNOSC if wid[:2] in ("rp", "rm")}
    for wid, p in p_wid.items():
        print(f"{wid}: średnie p {p.mean():.3f}, min {p.min():.4f}, maks {p.max():.3f}", flush=True)
    host_porz = None
    if tryb_odwz == "aktywnosc":  # persony forum malejąco po stopniu, remisy losowo (osobny RNG — nie zmienia sekwencji)
        r2 = np.random.default_rng(SEED + 1)
        st_h = np.array([G.degree(i) for i in range(n0)], float)
        host_porz = np.lexsort((r2.random(n0), -st_h))
        print(f"odwzorowanie: aktywnosc (kwantyle stopnia forum)", flush=True)
    pola = ["scenariusz", "widocznosc", "ziarna", "powt", "s", "kraw_wew", "st_ziaren_sr", "st_ziaren_max", "metoda", "auc"] + \
           [f"p{k}" for k in TOPK] + [f"pval{k}" for k in TOPK]
    with open(wyj, "w", encoding="utf-8", newline="") as f:
        wr = csv.DictWriter(f, fieldnames=pola)
        wr.writeheader()
        for sc, zestawy in scen.items():
            for wid in WIDOCZNOSC:
                t0 = time.time()
                for r in range(POWT):
                    grupa_n = czl if sc == "cala" else sorted(rng.choice(czl, size=30, replace=False).tolist())
                    zb = set(grupa_n)
                    ew = [(u, v) for u, v in widoczne(kraw, wid, rng, p_wid) if u in zb and v in zb]
                    mapa = odwzoruj(grupa_n, n0, rng, tryb_odwz, st_conti, host_porz)
                    H = G.copy()
                    H.add_edges_from((mapa[u], mapa[v]) for u, v in ew)
                    grupa = list(mapa.values())
                    for nazwa, z in zestawy.items():
                        zn = z if isinstance(z, list) else rng.choice(grupa_n, size=z, replace=False).tolist()
                        ziarna = [mapa[x] for x in zn]
                        pozyt = np.zeros(n0, dtype=bool)
                        pozyt[grupa] = True
                        kand = np.ones(n0, dtype=bool)
                        kand[ziarna] = False
                        y = pozyt[kand]
                        N, m = int(kand.sum()), int(y.sum())
                        for metoda, sco in oceny(H, ziarna, rng).items():
                            sco = sco[kand] + rng.random(N) * 1e-12
                            kol = np.argsort(-sco)
                            rk = rankdata(sco)
                            wiersz = {"scenariusz": sc, "widocznosc": wid, "ziarna": nazwa, "powt": r, "s": len(grupa),
                                      "kraw_wew": len(ew), "metoda": metoda,
                                      "st_ziaren_sr": round(float(np.mean([st_conti[x] for x in zn])), 2),
                                      "st_ziaren_max": max(st_conti[x] for x in zn),
                                      "auc": round((rk[y].sum() - m * (m + 1) / 2) / (m * (N - m)), 5)}
                            for k in TOPK:
                                h = int(y[kol[:k]].sum())
                                wiersz[f"p{k}"] = h / k
                                wiersz[f"pval{k}"] = hypergeom.sf(h - 1, N, m, k)
                            wr.writerow(wiersz)
                f.flush()
                print(f"{sc} {wid}: {time.time() - t0:.0f} s", flush=True)


if __name__ == "__main__":
    main()
