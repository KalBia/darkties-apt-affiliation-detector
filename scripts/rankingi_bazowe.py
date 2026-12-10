"""Rankingi metod odniesienia dla każdego podziału — protokół oceny v0 §8 (krok 2 z 3: metoda).

Metody (jak w E6, scripts/e6_conti_wstrzykniecie.py: oceny(); źródła tam — SybilRank NSDI 2012 §4.3, DP 4.4.1):
  losowa        wynik losowy (RNG z ziarna i identyfikatora podziału — powtarzalny);
  stopien       stopień w grafie (bez ziaren — punkt odniesienia dla artefaktu stopnia, lekcja 32);
  najkrotsza    −(liczba kroków do najbliższego ziarna); persony nieosiągalne bez wyniku (na końcu);
  wspolni       liczba ścieżek długości 2 od ziaren (wspólni sąsiedzi z ziarnami, z krotnością), = A·A·1_ziarna;
  ppr0.5, ppr0.85   personalizowany PageRank od ziaren (α = prawdopodobieństwo kontynuacji spaceru, jak alpha
                w networkx.pagerank; rekomendacja do decyzji 1: α = 0,5);
  ppr0.85_st    PPR α = 0,85 podzielony przez stopień (wariant wrażliwości; w E6 nieodporny).
Graf nieskierowany, bez wag i pętli (jak w E6). PPR liczony iteracją potęgową na macierzy rzadkiej; zbieżność
||x_t+1 − x_t||_1 < 1e-12; masa węzłów bez krawędzi wraca do ziaren (jak domyślnie w networkx). Zgodność z
networkx.pagerank sprawdza test_podzialy.py.

Wejście: katalog z podzialy_buduj.py (manifest.json) i grafy forów `--graf forum=lista_krawedzi.csv` (zrodlo, cel).
Wyjście: `<wyj>/<metoda>/<jednostka>/<fold_id>.csv` z kolumnami `persona,wynik` (tylko węzły grafu z wynikiem; reszta
populacji = bez wyniku). Metoda dostaje wyłącznie ziarna podziału — nie czyta wierszy testowych.

Użycie:
    python -I -X utf8 scripts/rankingi_bazowe.py --podzialy dane/podzialy --graf antichat=dane/azsecure/grafy/antichat_eve_b.csv
        --wyj dane/rankingi [--metody ppr0.5,stopien] [--schematy loo,blok]
"""
import argparse, csv, hashlib, json, os, sys
import numpy as np
from scipy import sparse
from scipy.sparse.csgraph import dijkstra

METODY = ["losowa", "stopien", "najkrotsza", "wspolni", "ppr0.5", "ppr0.85", "ppr0.85_st"]
SEED = 2026


def blad(msg):
    print("BŁĄD:", msg, file=sys.stderr)
    sys.exit(2)


class Graf:
    def __init__(self, sciezka, forum):
        idx, zr, ce = {}, [], []
        with open(sciezka, encoding="utf-8-sig", newline="") as f:
            for w in csv.DictReader(f):
                u, v = f"{forum}:{w['zrodlo']}", f"{forum}:{w['cel']}"
                for x in (u, v):
                    if x not in idx:
                        idx[x] = len(idx)
                if u != v:
                    zr.append(idx[u])
                    ce.append(idx[v])
        self.forum, self.idx = forum, idx
        self.wezly = [None] * len(idx)
        for p, i in idx.items():
            self.wezly[i] = p
        n = len(idx)
        A = sparse.coo_matrix((np.ones(len(zr)), (zr, ce)), shape=(n, n)).tocsr()
        A = ((A + A.T) > 0).astype(float).tocsr()
        self.A = A
        self.st = np.asarray(A.sum(1)).ravel()
        inv = np.divide(1.0, self.st, out=np.zeros(n), where=self.st > 0)
        self.M = (A @ sparse.diags(inv)).tocsr()  # kolumnowo stochastyczna (kolumny węzłów z krawędziami)
        self.wiszace = self.st == 0


def ppr(G, ziarna, alfa, tol=1e-12, maxit=10000):
    n = len(G.wezly)
    e = np.zeros(n)
    e[ziarna] = 1.0 / len(ziarna)
    x = e.copy()
    for _ in range(maxit):
        xn = alfa * (G.M @ x + x[G.wiszace].sum() * e) + (1 - alfa) * e
        if np.abs(xn - x).sum() < tol:
            return xn
        x = xn
    raise RuntimeError("PPR nie zbiegł")


def rankuj(G, metoda, ziarna, ziarno_rng):
    """ziarna: indeksy węzłów grafu. Zwraca wektor wyników długości n (np.nan = bez wyniku)."""
    n = len(G.wezly)
    if metoda == "losowa":
        return np.random.default_rng(ziarno_rng).random(n)
    if metoda == "stopien":
        return G.st.copy()
    if not len(ziarna):
        return np.full(n, np.nan)
    if metoda == "najkrotsza":
        d = dijkstra(G.A, indices=list(ziarna), unweighted=True, min_only=True)
        return np.where(np.isfinite(d), -d, np.nan)
    if metoda == "wspolni":
        s = np.zeros(n)
        np.add.at(s, ziarna, 1.0)
        return G.A @ (G.A @ s)
    if metoda in ("ppr0.5", "ppr0.85"):
        return ppr(G, ziarna, float(metoda[3:]))
    if metoda == "ppr0.85_st":
        return ppr(G, ziarna, 0.85) / np.maximum(G.st, 1)
    raise ValueError(f"nieznana metoda {metoda!r}")


def ziarno_podzialu(jednostka, fold_id, seed=SEED):
    return int(hashlib.sha256(f"{seed}:{jednostka}:{fold_id}".encode()).hexdigest()[:16], 16)


def czytaj_podzialy(sciezka, schematy=None):
    """{fold_id: {"schemat", "seed": [...], "test": [(persona, blok)], "wyl": set, "ziaren_blokow"}}."""
    out = {}
    with open(sciezka, encoding="utf-8-sig", newline="") as f:
        for w in csv.DictReader(f):
            if schematy and w["schemat"] not in schematy:
                continue
            d = out.setdefault(w["fold_id"], {"schemat": w["schemat"], "seed": [], "test": [], "wyl": set(),
                                              "ziaren_blokow": int(w["ziaren_blokow"])})
            if w["rola"] == "seed":
                d["seed"].append(w["persona"])
            elif w["rola"] == "test":
                d["test"].append((w["persona"], w["blok"]))
            else:
                d["wyl"].add(w["persona"])
    return out


def wczytaj_grafy(lista):
    grafy = {}
    for s in lista:
        if "=" not in s:
            blad(f"--graf {s!r}: oczekiwane forum=sciezka")
        forum, sc = s.split("=", 1)
        grafy[forum] = Graf(sc, forum)
    return grafy


def zapisz_ranking(sciezka, wezly, wynik):
    with open(sciezka, "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(["persona", "wynik"])
        for p, x in zip(wezly, wynik):
            if not np.isnan(x):
                w.writerow([p, repr(float(x))])


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--podzialy", required=True)
    ap.add_argument("--graf", action="append", default=[])
    ap.add_argument("--wyj", required=True)
    ap.add_argument("--metody", default=",".join(METODY))
    ap.add_argument("--schematy", default="loo,blok,krzywa,dowod,dokument")
    a = ap.parse_args(argv)
    metody = [m for m in a.metody.split(",") if m]
    if set(metody) - set(METODY):
        blad(f"nieznane metody {sorted(set(metody) - set(METODY))}")
    schematy = set(a.schematy.split(","))
    man = json.load(open(os.path.join(a.podzialy, "manifest.json"), encoding="utf-8"))
    grafy = wczytaj_grafy(a.graf)
    for jedn, info in sorted(man["jednostki"].items()):
        if info["forum"] not in grafy:
            blad(f"brak grafu dla forum {info['forum']!r} (jednostka {jedn})")
        G = grafy[info["forum"]]
        foldy = czytaj_podzialy(os.path.join(a.podzialy, jedn, "folds.csv"), schematy)
        bez_ziaren = 0
        for m in metody:
            kat = os.path.join(a.wyj, m, jedn)
            os.makedirs(kat, exist_ok=True)
            for fid, d in sorted(foldy.items()):
                z = [G.idx[p] for p in d["seed"] if p in G.idx]
                if not z and m == metody[0]:
                    bez_ziaren += 1
                zapisz_ranking(os.path.join(kat, f"{fid}.csv"), G.wezly,
                               rankuj(G, m, z, ziarno_podzialu(jedn, fid)))
        print(f"{jedn}: {len(foldy)} podziałów × {len(metody)} metod; podziały bez ziarna w grafie: {bez_ziaren}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
