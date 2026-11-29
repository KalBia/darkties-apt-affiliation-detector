"""Ocena rankingu person — wspólna dla E2b (główny test rankingu) oraz E3, E4a, E4b, E5, E6.
Opis i uzasadnienie: docs/feasibility_tests_2026-11_part2.md §2; protokół: docs/evaluation_protocol.md §6.

FORMAT WEJŚCIA (interfejs dla potoków zespołu)
  ranking   CSV `persona,wynik` — wyższy wynik = persona bardziej prawdopodobnie afiliowana. `persona` to dowolny
            identyfikator napisowy (np. `antichat:EoGeneo`), identyczny jak w pliku etykiet. Bez duplikatów, wynik
            skończony. Jeden plik = jedna metoda / jeden przebieg.
  etykiety  CSV z kolumną `persona` (pozytywy). Opcjonalnie `zysk` (relewancja do nDCG, > 0; domyślnie 1) i dowolne
            kolumny do warstwowania (np. `tier`).
  ziarna    (opcjonalnie) CSV z kolumną `persona`: wejście metody — wyłączane z oceny.
  wszystkie (opcjonalnie) CSV z kolumną `persona`: pełna populacja kandydatów. Persony bez wyniku w rankingu trafiają
            na koniec (jeden wspólny remis), więc metoda oceniająca tylko część grafu nie zyskuje na pominięciach.
            Bez tego pliku populacja = persony z rankingu ∪ pozytywy (pozytywy bez wyniku — też na koniec).
  cechy     (opcjonalnie) CSV `persona,<liczby…>` (np. liczba postów, staż w dniach) do dopasowanych negatywów.

METRYKI (DP 4.2.2: precyzja w top-10/50/200, krzywe PR, nDCG, test permutacyjny)
  Remisy — wszystkie metryki jako ŚREDNIA po wszystkich porządkach zgodnych z wynikami (McSherry i Najork, ECIR 2008,
  LNCS 4956, s. 414–421, `[L-rec][treść]`: P@k s. 417, AP s. 418, nDCG s. 420). Remisy są tu realne: PPR = 0 poza
  zasięgiem ziaren, persony bez wyniku na końcu.
  P@k   ułamek pozytywów wśród pierwszych k (McSherry–Najork s. 417). Gdy granica k nie przecina remisu, dodatkowo
        dokładna p-wartość hipergeometryczna (jak w w13_wstrzykiwanie.py i e6_conti_wstrzykniecie.py).
  AP    średnia precyzja (pole pod krzywą PR), wariant z remisami McSherry–Najork s. 418 w postaci zamkniętej po
        grupach. Bez remisów = sklearn.metrics.average_precision_score; Z REMISAMI sklearn liczy co innego (jedna
        precyzja dla całej grupy remisu), więc nie jest tu wzorcem.
  nDCG  dyskonto 1/log2(pozycja+1), zysk = wartość `zysk` (domyślnie 1), remisy uśredniane (McSherry–Najork s. 420;
        = sklearn.metrics.ndcg_score(ignore_ties=False), scikit-learn 1.6.1 [DOK]); pełna i @k.
  AUC   z rang średnich (Mann–Whitney) — przy remisach równa średniej po porządkach (para w remisie = 1/2).
  Kontrola w scripts/test_ocena_rankingu.py: wszystkie metryki z remisami = średnia po pełnym przeglądzie porządków;
  nDCG i AUC (z remisami) oraz AP (bez remisów) = scikit-learn.

  Test permutacyjny (DP 4.2.2: „repeatedly shuffle the labels”): etykiety (z zyskami) losowo przypisane personom
  populacji, NPERM razy; p = (1 + #{metryka_perm >= metryka_obs}) / (NPERM + 1), jednostronnie (lepiej niż losowo).
  Phipson i Smyth, Stat. Appl. Genet. Mol. Biol. 9(1):39, 2010, `[L-rec][treść]` s. 6–7: (b+1)/(m+1) to dokładna
  p-wartość przy permutacjach bez powtórzeń; przy losowaniu niezależnym (tu) dokładna jest nieco mniejsza (§6), więc
  ta wartość jest lekko zachowawcza. Te same permutacje (to samo ziarno RNG) dla każdego pliku o tej samej populacji.
  Hipoteza zerowa: ranking niezwiązany z etykietami. „Lepiej niż losowo” to nie „lepiej niż aktywność persony” — do
  tego służą dopasowane negatywy (niżej).

  Negatywy to persony NIEOZNACZONE, nie potwierdzone negatywy: część może być afiliowana. Wtedy AUC i krzywe PR
  liczone względem znanych etykiet są zaniżone (Jain, White i Radivojac, AAAI 2017, `[L-rec][treść]` s. 1–2 i 6);
  korekta wymaga odsetka pozytywów wśród nieoznaczonych, którego nie znamy — raportować wyniki nieskorygowane jako
  ostrożne, a precyzję wśród zgłoszonych bez etykiety ocenia E7.

ANALIZY DODATKOWE
  --szum f1,f2  szum etykiet w najgorszym przypadku (DP 4.1, 4.6 E6 część 2: „a fixed fraction of the labels is
                assumed to be incorrect”): ceil(f·m) pozytywów o NAJWYŻSZYCH wynikach uznanych za błędne
                (→ negatywy). Dla P@k, AP, AUC i binarnego nDCG to minimum po wszystkich wyborach, także z remisami
                (sprawdzone siłowo w teście). Uwaga: przy AP w konwencji sklearn (jedna precyzja dla grupy remisu)
                tak nie jest — to był powód przejścia na AP McSherry–Najork. Przy zyskach stopniowanych nDCG z szumem
                nie jest gwarantowanym minimum. Wartości f nie podaje DP — [Predykcja].
  --warstwa K   metryki osobno dla każdej wartości kolumny K etykiet (np. tier); pozytywy innych warstw usuwane
                z populacji (nie liczą się jako negatywy).
  --cechy C     dopasowane negatywy (H1: „matched non-affiliated personas”): zachłanne dopasowanie c:1 bez zwracania,
                odległość Mahalanobisa na log1p(cech) z kowariancją puli negatywów (Stuart, Statistical Science
                25(1):1–21, 2010, `[L-rec][treść]` s. 7–9; log1p — [Predykcja]: liczby postów są skośne, a Mahalanobis
                gorzej działa przy cechach nienormalnych, s. 7). c = --na-pozytyw (domyślnie 5, [Predykcja]; więcej
                negatywów = mniejsza wariancja, większe obciążenie, s. 9). Diagnostyka równowagi (s. 11–12): SMD przed
                i po, stosunek wariancji, progi |SMD| < 0,25 i 0,5–2 (Rubin 2001 według Stuart). Statystyka: średnio,
                jaki ułamek dopasowanych negatywów ma niższy wynik niż ich pozytyw (remis = 1/2). Test: permutacja
                wewnątrz zestawów (który element zestawu jest pozytywem), NPERM razy.

Użycie:
    python -I -X utf8 scripts/ocena_rankingu.py --etykiety E.csv --ranking A.csv B.csv --wyj wynik.json
        [--ziarna Z.csv] [--wszystkie U.csv] [--k 10,50,200] [--perm 10000] [--szum 0.1,0.2,0.3]
        [--warstwa tier] [--cechy C.csv --na-pozytyw 5] [--pr krzywa_pr.csv]

Wyjście: JSON (same agregaty, bez nazw person) + tabela na ekranie. Kod wyjścia 2 przy błędzie wejścia.
"""
import argparse, csv, json, math, sys
import numpy as np
from scipy.stats import hypergeom

SEED = 2026
K_DOMYSLNE = (10, 50, 200)  # DP 4.2.2
NPERM_DOMYSLNE = 10000      # [Predykcja]; najmniejsza możliwa p = 1/(NPERM+1)
NA_POZYTYW = 5              # [Predykcja]


class Uklad:
    """Populacja posortowana malejąco po wyniku, z grupami remisów. Metryki liczone z (grupa, zysk) pozytywów,
    więc jedna permutacja kosztuje O(m), nie O(N)."""

    def __init__(self, wynik, k_list):
        wynik = np.asarray(wynik, float)
        self.N = N = len(wynik)
        self.k_list = list(k_list)
        kol = np.argsort(-wynik, kind="stable")
        s = wynik[kol]
        nowa = np.ones(N, bool)
        nowa[1:] = s[1:] != s[:-1]
        gid = np.cumsum(nowa) - 1
        self.grupa = np.empty(N, np.int64)  # grupa remisu każdej persony (indeks populacji)
        self.grupa[kol] = gid
        start = np.flatnonzero(nowa)
        rozm = np.diff(np.append(start, N))
        self.cum_rozm = np.cumsum(rozm).astype(float)         # liczba person w grupach <= g
        self.sr_ranga = N - (2 * start + rozm - 1) / 2.0       # średnia ranga rosnąca (1 = najniższy wynik)
        # AP z remisami (McSherry i Najork 2008, s. 5): pozycje j = t+1 … t+n grupy; q = j - t - 1.
        # H1 = sum_q 1/(t+1+q),  A = sum_q q/(t+1+q) = n - (t+1)·H1.
        self.t, self.n = start.astype(float), rozm.astype(float)
        self.H1 = np.add.reduceat(1.0 / np.arange(1, N + 1), start)
        self.A = self.n - (self.t + 1) * self.H1
        self.dysk = 1.0 / np.log2(np.arange(2, N + 2))
        self.dysk_gr = {}
        for k in self.k_list + [None]:
            d = self.dysk.copy()
            if k is not None:
                d[k:] = 0.0
            self.dysk_gr[k] = np.add.reduceat(d, start) / rozm  # średnie dyskonto w grupie (remisy uśrednione)
        self.ulamek = {k: np.clip(k - start, 0, rozm) / rozm for k in self.k_list}  # część grupy w top-k
        self.granica_czysta = {k: k < N and bool(nowa[k]) for k in self.k_list}

    def idcg(self, zyski):
        idl = np.sort(np.asarray(zyski, float))[::-1]
        return {k: float((idl[:n] * self.dysk[:n]).sum())
                for k in self.k_list + [None] for n in [len(idl) if k is None else min(k, len(idl))]}

    def ap_skladniki(self, g, r, R):
        """Wkład grup g (r pozytywów w grupie, R pozytywów w grupach wcześniejszych) do sumy AP·m — wzór McSherry
        i Najork 2008, s. 5: sum_j (r/n)·(R + (j-t-1)(r-1)/(n-1) + 1)/j, w postaci zamkniętej."""
        r, R, n = np.asarray(r, float), np.asarray(R, float), self.n[g]
        wsp = np.divide(r - 1, n - 1, out=np.zeros_like(r), where=n > 1)
        return r / n * ((R + 1) * self.H1[g] + wsp * self.A[g])

    def metryki(self, gr, z, idcg):
        """gr: grupy remisów pozytywów; z: ich zyski (> 0)."""
        m, N = len(gr), self.N
        out = {f"P@{k}": float(self.ulamek[k][gr].sum() / k) for k in self.k_list}
        g, r = np.unique(gr, return_counts=True)
        out["AP"] = float(self.ap_skladniki(g, r, np.cumsum(r) - r).sum() / m)
        out["AUC"] = float((self.sr_ranga[gr].sum() - m * (m + 1) / 2) / (m * (N - m)))
        for k in self.k_list + [None]:
            out["nDCG" if k is None else f"nDCG@{k}"] = float((z * self.dysk_gr[k][gr]).sum() / idcg[k])
        return out


def ocen(wynik, zysk, k_list=K_DOMYSLNE, nperm=NPERM_DOMYSLNE, seed=SEED, krzywa=False):
    """wynik: N wyników populacji (−inf = bez wyniku); zysk: N wartości (0 = negatyw, > 0 = pozytyw)."""
    wynik, zysk = np.asarray(wynik, float), np.asarray(zysk, float)
    pos = np.flatnonzero(zysk > 0)
    m, N = len(pos), len(wynik)
    if m == 0 or m == N:
        raise ValueError(f"potrzebny co najmniej jeden pozytyw i jeden negatyw (N={N}, m={m})")
    u = Uklad(wynik, k_list)
    z = zysk[pos]
    idcg = u.idcg(z)
    obs = u.metryki(u.grupa[pos], z, idcg)
    nazwy = list(obs)
    rng = np.random.default_rng(seed)
    rozk = np.empty((nperm, len(nazwy)))
    for b in range(nperm):
        mb = u.metryki(u.grupa[rng.choice(N, m, replace=False)], z, idcg)
        rozk[b] = [mb[n] for n in nazwy]
    wyn = {}
    for j, n in enumerate(nazwy):
        wyn[n] = {"wartosc": obs[n], "p_perm": (1 + int((rozk[:, j] >= obs[n] - 1e-12).sum())) / (nperm + 1),
                  "losowo_srednio": float(rozk[:, j].mean())}
    for k in k_list:
        if u.granica_czysta[k]:
            h = int(round(obs[f"P@{k}"] * k))
            wyn[f"P@{k}"]["p_hipergeom"] = float(hypergeom.sf(h - 1, N, m, k))
    res = {"N": N, "pozytywy": m, "nperm": nperm, "metryki": wyn}
    if krzywa:
        c = np.bincount(u.grupa[pos], minlength=len(u.cum_rozm))
        tp = np.cumsum(c)
        res["krzywa_pr"] = [{"recall": float(tp[g] / m), "precision": float(tp[g] / u.cum_rozm[g])}
                            for g in np.flatnonzero(c)]
    return res


def najgorszy_szum(wynik, zysk, f):
    """ceil(f·m) pozytywów o najwyższych wynikach uznanych za błędne (→ negatywy). Zwraca (nowe zyski, r).
    Dla P@k, AP, AUC i binarnego nDCG (wszystkie z remisami jako średnia po porządkach) to minimum po wszystkich
    wyborach r pozytywów — sprawdzone siłowo w teście (t_szum)."""
    wynik, zysk = np.asarray(wynik, float), np.asarray(zysk, float)
    pos = np.flatnonzero(zysk > 0)
    r = math.ceil(f * len(pos) - 1e-9)
    kol = pos[np.argsort(-wynik[pos], kind="stable")]
    z2 = zysk.copy()
    z2[kol[:r]] = 0.0
    return z2, r


def ocen_szum(wynik, zysk, f, k_list=K_DOMYSLNE, nperm=NPERM_DOMYSLNE, seed=SEED):
    """Metryki przy najgorszym szumie f z testem permutacyjnym."""
    z2, r = najgorszy_szum(wynik, zysk, f)
    wpis = {"zmienione_etykiety": r}
    if (z2 > 0).sum() > 0:
        wpis.update(ocen(wynik, z2, k_list, nperm, seed)["metryki"])
    return wpis


def dopasuj(X, pos, neg, c, rng):
    """Zachłanne dopasowanie c:1 najbliższych sąsiadów bez zwracania, odległość Mahalanobisa z macierzą kowariancji
    puli negatywów (Stuart 2010, Statistical Science, s. 7–9: Mahalanobis dobrze działa przy < 8 cechach; dla ATT
    kowariancja grupy kontrolnej; kolejność dopasowania zachłannego losowa, ustalone ziarno RNG).
    X: cechy po log1p (wiersz = persona populacji)."""
    S = np.atleast_2d(np.cov(X[neg], rowvar=False))
    VI = np.linalg.pinv(S)
    dostep = np.zeros(len(X), bool)
    dostep[neg] = True
    zestawy = []
    for i in rng.permutation(pos):
        kand = np.flatnonzero(dostep)
        if len(kand) < c:
            break
        roz = X[kand] - X[i]
        d = np.einsum("ij,jk,ik->i", roz, VI, roz)
        wyb = kand[np.argsort(d, kind="stable")[:c]]
        dostep[wyb] = False
        zestawy.append((int(i), wyb))
    return zestawy


def rownowaga(X, pos, neg, zestawy, nazwy):
    """Diagnostyka równowagi (Stuart 2010, s. 11–12): standaryzowana różnica średnich (odchylenie standardowe pełnej
    grupy pozytywów, to samo przed i po dopasowaniu) i stosunek wariancji; progi |SMD| < 0,25 i wariancje 0,5–2
    (Rubin 2001 według Stuart, s. 12). Liczone na skali dopasowania (log1p)."""
    dop = np.concatenate([w for _, w in zestawy]) if zestawy else np.array([], int)
    Xp, Xn, Xd = X[pos], X[neg], X[dop]
    sd = Xp.std(0, ddof=1) if len(pos) > 1 else np.full(X.shape[1], np.nan)
    out = {}
    for j, nm in enumerate(nazwy):
        smd = lambda Y: float((Xp[:, j].mean() - Y[:, j].mean()) / sd[j]) if sd[j] > 0 else None
        vr = float(Xp[:, j].var(ddof=1) / Xd[:, j].var(ddof=1)) if len(dop) > 1 and Xd[:, j].var() > 0 and len(pos) > 1 else None
        out[nm] = {"smd_przed": smd(Xn), "smd_po": smd(Xd) if len(dop) else None, "stosunek_wariancji_po": vr}
        out[nm]["w_progach"] = (out[nm]["smd_po"] is not None and abs(out[nm]["smd_po"]) < 0.25
                                and vr is not None and 0.5 <= vr <= 2)
    return out


def ocen_dopasowane(wynik, zestawy, nperm=NPERM_DOMYSLNE, seed=SEED):
    S = np.array([[wynik[i], *wynik[w]] for i, w in zestawy], float)  # zestaw × (pozytyw, negatywy…)
    n, c = S.shape[0], S.shape[1] - 1
    mniej = (S[:, :, None] > S[:, None, :]).sum(2)
    rowne = (S[:, :, None] == S[:, None, :]).sum(2) - 1
    F = (mniej + 0.5 * rowne) / c  # F[s, j]: ułamek pozostałych w zestawie z niższym wynikiem niż element j
    obs = float(F[:, 0].mean())
    rng = np.random.default_rng(seed)
    rozk = F[np.arange(n), rng.integers(0, c + 1, size=(nperm, n))].mean(1)
    return {"zestawy": n, "negatywow_na_pozytyw": c, "wartosc": obs,
            "p_perm": (1 + int((rozk >= obs - 1e-12).sum())) / (nperm + 1), "losowo_srednio": float(rozk.mean())}


# ---------- wiersz poleceń ----------

def blad(msg):
    print("BŁĄD:", msg, file=sys.stderr)
    sys.exit(2)


def wczytaj(sciezka, wymagane):
    with open(sciezka, encoding="utf-8-sig", newline="") as f:
        r = csv.DictReader(f)
        pola = r.fieldnames or []
        brak = [k for k in wymagane if k not in pola]
        if brak:
            blad(f"{sciezka}: brak kolumn {brak} (są: {pola})")
        wiersze = list(r)
    zle = sum(1 for w in wiersze if not (w.get("persona") or "").strip())
    if zle:
        blad(f"{sciezka}: {zle} wierszy z pustą personą")
    return wiersze, pola


def jako_slownik(wiersze, sciezka):
    d = {}
    for w in wiersze:
        if w["persona"] in d:
            blad(f"{sciezka}: powtórzona persona w wierszu {len(d) + 2}")
        d[w["persona"]] = w
    return d


def wczytaj_ranking(sciezka):
    d = {}
    for p, w in jako_slownik(wczytaj(sciezka, ["persona", "wynik"])[0], sciezka).items():
        try:
            x = float(w["wynik"])
        except ValueError:
            blad(f"{sciezka}: wynik nie jest liczbą: {w['wynik']!r}")
        if not math.isfinite(x):
            blad(f"{sciezka}: wynik nieskończony lub NaN")
        d[p] = x
    if not d:
        blad(f"{sciezka}: pusty ranking")
    return d


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--etykiety", required=True)
    ap.add_argument("--ranking", required=True, nargs="+")
    ap.add_argument("--wyj", required=True)
    ap.add_argument("--ziarna")
    ap.add_argument("--wszystkie")
    ap.add_argument("--k", default=",".join(map(str, K_DOMYSLNE)))
    ap.add_argument("--perm", type=int, default=NPERM_DOMYSLNE)
    ap.add_argument("--szum", default="")
    ap.add_argument("--warstwa")
    ap.add_argument("--cechy")
    ap.add_argument("--na-pozytyw", type=int, default=NA_POZYTYW)
    ap.add_argument("--pr")
    a = ap.parse_args()
    k_list = [int(x) for x in a.k.split(",")]
    szumy = [float(x) for x in a.szum.split(",") if x]

    et_w, et_pola = wczytaj(a.etykiety, ["persona"])
    etyk = jako_slownik(et_w, a.etykiety)
    if a.warstwa and a.warstwa not in et_pola:
        blad(f"{a.etykiety}: brak kolumny warstwy {a.warstwa!r}")
    zysk_et = {}
    for p, w in etyk.items():
        try:
            zysk_et[p] = float(w["zysk"]) if "zysk" in et_pola and w["zysk"] != "" else 1.0
        except ValueError:
            blad(f"{a.etykiety}: zysk nie jest liczbą: {w['zysk']!r}")
        if not zysk_et[p] > 0:
            blad(f"{a.etykiety}: zysk musi być > 0 (persona w wierszu pliku etykiet)")
    ziarna = set(jako_slownik(wczytaj(a.ziarna, ["persona"])[0], a.ziarna)) if a.ziarna else set()
    wszystkie = list(jako_slownik(wczytaj(a.wszystkie, ["persona"])[0], a.wszystkie)) if a.wszystkie else None
    cechy = None
    if a.cechy:
        c_w, c_pola = wczytaj(a.cechy, ["persona"])
        kol = [k for k in c_pola if k != "persona"]
        if not kol:
            blad(f"{a.cechy}: brak kolumn z cechami")
        try:
            cechy = {p: [float(w[k]) for k in kol] for p, w in jako_slownik(c_w, a.cechy).items()}
        except ValueError:
            blad(f"{a.cechy}: cecha nie jest liczbą")
        if any(x < 0 or not math.isfinite(x) for v in cechy.values() for x in v):
            blad(f"{a.cechy}: cechy muszą być skończone i >= 0 (log1p)")

    wyniki, krzywe = [], []
    for plik in a.ranking:
        rank = wczytaj_ranking(plik)
        if wszystkie is not None:
            U0 = wszystkie
            zbW = set(wszystkie)
            poza = sum(1 for p in rank if p not in zbW)
        else:
            U0 = sorted(set(rank) | set(etyk))
            poza = 0
        zbU = set(U0)
        U = [p for p in U0 if p not in ziarna]
        info = {"ranking": plik, "persony_rankingu_poza_populacja": poza,
                "ziarna_wylaczone": len(zbU & ziarna),
                "pozytywy_poza_populacja": sum(1 for p in etyk if p not in zbU),
                "pozytywy_bez_wyniku": sum(1 for p in etyk if p in zbU and p not in ziarna and p not in rank)}
        wynik = np.array([rank.get(p, -np.inf) for p in U])
        zysk = np.array([zysk_et.get(p, 0.0) for p in U])
        try:
            info.update(ocen(wynik, zysk, k_list, a.perm, SEED, krzywa=bool(a.pr)))
        except ValueError as e:
            blad(f"{plik}: {e}")
        for g in info.pop("krzywa_pr", []):
            krzywe.append({"ranking": plik, **g})
        if szumy:
            info["szum_najgorszy"] = {}
            for f in szumy:
                info["szum_najgorszy"][str(f)] = ocen_szum(wynik, zysk, f, k_list, a.perm, SEED)
        if a.warstwa:
            info["warstwy"] = {}
            for v in sorted({etyk[p][a.warstwa] for p in etyk}):
                inne = {p for p in etyk if etyk[p][a.warstwa] != v}
                maska = np.array([p not in inne for p in U])
                if (zysk[maska] > 0).sum() == 0:
                    info["warstwy"][v] = {"pozytywy": 0}
                    continue
                info["warstwy"][v] = ocen(wynik[maska], zysk[maska], k_list, a.perm, SEED)
        if cechy is not None:
            idx = [i for i, p in enumerate(U) if p in cechy]
            X = np.log1p(np.array([cechy[U[i]] for i in idx]))
            lok_pos = [j for j, i in enumerate(idx) if zysk[i] > 0]
            lok_neg = [j for j, i in enumerate(idx) if zysk[i] == 0]
            zest = dopasuj(X, lok_pos, lok_neg, a.na_pozytyw, np.random.default_rng(SEED))
            wp = {"pozytywy_bez_cech": int((zysk > 0).sum()) - len(lok_pos)}
            if zest:
                wp.update(ocen_dopasowane(wynik[idx], zest, a.perm, SEED))
                wp["rownowaga"] = rownowaga(X, [i for i, _ in zest], lok_neg, zest, kol)
            info["dopasowane_negatywy"] = wp
        wyniki.append(info)

        print(f"\n== {plik}: N {info['N']}, pozytywy {info['pozytywy']} (bez wyniku {info['pozytywy_bez_wyniku']}, "
              f"poza populacją {info['pozytywy_poza_populacja']}), ziarna wyłączone {info['ziarna_wylaczone']}")
        print(f"{'metryka':<11}{'wartość':>9}{'losowo':>9}{'p_perm':>10}{'p_hiperg':>11}")
        for n, v in info["metryki"].items():
            ph = f"{v['p_hipergeom']:.3g}" if "p_hipergeom" in v else "-"
            print(f"{n:<11}{v['wartosc']:>9.4f}{v['losowo_srednio']:>9.4f}{v['p_perm']:>10.3g}{ph:>11}")
        for f, w in info.get("szum_najgorszy", {}).items():
            s = ", ".join(f"{n} {w[n]['wartosc']:.3f} (p {w[n]['p_perm']:.3g})" for n in ("P@10", "AP", "AUC") if n in w)
            print(f"szum {f}: zmienione {w['zmienione_etykiety']}; {s or 'brak pozytywów'}")
        for v, w in info.get("warstwy", {}).items():
            if w.get("pozytywy"):
                print(f"warstwa {v}: pozytywy {w['pozytywy']}, AP {w['metryki']['AP']['wartosc']:.3f} "
                      f"(p {w['metryki']['AP']['p_perm']:.3g}), AUC {w['metryki']['AUC']['wartosc']:.3f}")
        if "dopasowane_negatywy" in info and "wartosc" in info["dopasowane_negatywy"]:
            d = info["dopasowane_negatywy"]
            print(f"dopasowane: {d['zestawy']} zestawów × {d['negatywow_na_pozytyw']}, wynik {d['wartosc']:.3f} "
                  f"(losowo {d['losowo_srednio']:.3f}, p {d['p_perm']:.3g})")
            for nm, b in d["rownowaga"].items():
                f3 = lambda x: "-" if x is None else f"{x:+.2f}"
                print(f"  równowaga {nm}: SMD przed {f3(b['smd_przed'])}, po {f3(b['smd_po'])}, stosunek wariancji "
                      f"{f3(b['stosunek_wariancji_po'])} — {'w progach' if b['w_progach'] else 'POZA PROGAMI'}")

    with open(a.wyj, "w", encoding="utf-8") as f:
        json.dump({"seed": SEED, "k": k_list, "wyniki": wyniki}, f, ensure_ascii=False, indent=1)
    if a.pr:
        with open(a.pr, "w", encoding="utf-8", newline="") as f:
            w = csv.DictWriter(f, fieldnames=["ranking", "recall", "precision"])
            w.writeheader()
            w.writerows(krzywe)


if __name__ == "__main__":
    main()
