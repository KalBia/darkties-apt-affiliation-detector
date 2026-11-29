"""E6 — warianty odporności (raport część 2 §3): czy wnioski E6 przetrwają zmianę dwóch założeń bez źródła.

Wejście: pliki z scripts/e6_conti_wstrzykniecie.py — bazowy (odwzorowanie losowe, widoczność q*/w*) i warianty:
„aktywnosc” (odwzorowanie po kwantylach stopnia) oraz „rola” (widoczność rp*/rm* zależna od pozycji w grupie).

Użycie:
    python -I -X utf8 scripts/e6_odpornosc.py dane/conti/e6_odpornosc.txt --baza dane/conti/e6_rutor_v2.csv dane/conti/e6_antichat_v2.csv --warianty dane/conti/e6_rutor_aktywnosc.csv dane/conti/e6_antichat_aktywnosc.csv dane/conti/e6_rutor_rola.csv dane/conti/e6_antichat_rola.csv

Analizy (ustalone PRZED obejrzeniem wyników wariantów, 2026-11-28; C7):
  W1. Poziom: średnie P@50 (i P@10) metod ppr_0.5, ppr_0.85_przez_stopien, najkr_sciezka, stopien dla ziaren los5,
      doj_role4, doj10 (scenariusz „cala”) i los5 („los30”): wariant vs baza przy tej samej oczekiwanej widoczności
      (rp/rm q ↔ baza q; aktywnosc wid ↔ baza wid).
  W2. Porównanie sparowane PPR vs najkrótsza ścieżka (wniosek E6 4a: „PPR α = 0,5 nigdy gorszy, 0/96”) — w każdym
      pliku wariantu osobno, różnica P@50 w tych samych powtórzeniach, test permutacyjny ze zmianą znaków (20 000)
      i Holm; RODZINA = wszystkie porównania „ppr_0.5 lub ppr_0.85_przez_stopien vs najkr_sciezka” we wszystkich
      plikach wariantów (jak e6_analiza.py A, ale osobna rodzina — inny wniosek: odporność).
  W3. Artefakt stopnia (lekcja 32): w ilu konfiguracjach średnie P@50 baseline'u „stopien” ≥ ppr_0.5.
  W4. Jakość ziaren: Spearman(stopień ziarna w Conti, P@50) dla 1 losowego ziarna, scenariusz „cala”, ppr_0.5.
"""
import csv, os, sys
from collections import defaultdict
import numpy as np
from scipy.stats import spearmanr

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from e6_analiza import perm_test, holm, SEED  # noqa: E402

METODY = ["ppr_0.5", "ppr_0.85_przez_stopien", "najkr_sciezka", "stopien"]
ZIARNA = [("cala", "los5"), ("cala", "doj_role4"), ("cala", "doj10"), ("los30", "los5")]


def wczytaj(plik):
    with open(plik, encoding="utf-8") as f:
        return list(csv.DictReader(f))


def nazwa(p):
    return os.path.basename(p).replace(".csv", "")


def forum(p):
    return nazwa(p).split("_")[1]


def odpowiednik(wid):
    return "q" + wid[2:] if wid[:2] in ("rp", "rm") else wid


def srednie(rows):
    g = defaultdict(list)
    for r in rows:
        g[(r["scenariusz"], r["widocznosc"], r["ziarna"], r["metoda"])].append((float(r["p50"]), float(r["p10"])))
    return {k: (np.mean([a for a, _ in v]), np.mean([b for _, b in v]), len(v)) for k, v in g.items()}


def main():
    wyj = sys.argv[1]
    a = sys.argv[2:]
    baza = a[a.index("--baza") + 1:a.index("--warianty")]
    warianty = a[a.index("--warianty") + 1:]
    out = open(wyj, "w", encoding="utf-8")

    def log(*x):
        s = " ".join(str(y) for y in x)
        print(s, flush=True)
        out.write(s + "\n")

    sr_baza = {forum(p): srednie(wczytaj(p)) for p in baza}
    rng = np.random.default_rng(SEED)
    testy, art = [], []
    log("## W1. P@50 (P@10) — wariant vs baza przy tej samej oczekiwanej widoczności")
    for p in warianty:
        rows = wczytaj(p)
        sr, b = srednie(rows), sr_baza[forum(p)]
        log(f"\n### {nazwa(p)}  (baza: {forum(p)} v2)")
        log(f"{'scen':<6}{'ziarna':<10}{'wid':<7}" + "".join(f"{m[:12]:>26}" for m in METODY))
        for sc, zi in ZIARNA:
            for wid in sorted({k[1] for k in sr if k[0] == sc and k[2] == zi}):
                kom = []
                for m in METODY:
                    v, bb = sr.get((sc, wid, zi, m)), b.get((sc, odpowiednik(wid), zi, m))
                    kom.append(f"{v[0]:.2f} ({v[1]:.2f}) / baza {bb[0]:.2f}" if v and bb else "-")
                log(f"{sc:<6}{zi:<10}{wid:<7}" + "".join(f"{x:>26}" for x in kom))
                v, s = sr.get((sc, wid, zi, "ppr_0.5")), sr.get((sc, wid, zi, "stopien"))
                if v and s:
                    art.append((nazwa(p), sc, wid, zi, s[0] >= v[0], s[0], v[0]))
        # W2 — porównanie sparowane
        idx = defaultdict(dict)
        for r in rows:
            idx[(r["scenariusz"], r["widocznosc"], r["ziarna"])].setdefault(r["metoda"], {})[int(r["powt"])] = float(r["p50"])
        for kfg, m in idx.items():
            for met in ("ppr_0.5", "ppr_0.85_przez_stopien"):
                rep = sorted(set(m[met]) & set(m["najkr_sciezka"]))
                d = [m[met][x] - m["najkr_sciezka"][x] for x in rep]
                testy.append((nazwa(p), *kfg, met, float(np.mean(d)), perm_test(d, rng)))

    adj = holm([t[-1] for t in testy])
    log(f"\n## W2. PPR vs najkrótsza ścieżka — różnica P@50 sparowana, Holm na {len(testy)} testów (rodzina: warianty)")
    for met in ("ppr_0.5", "ppr_0.85_przez_stopien"):
        for p in warianty:
            sel = [(t, q) for t, q in zip(testy, adj) if t[4] == met and t[0] == nazwa(p)]
            lep = sum(1 for t, q in sel if q < 0.05 and t[5] > 0)
            gor = sum(1 for t, q in sel if q < 0.05 and t[5] < 0)
            log(f"{met:<24}{nazwa(p):<24} lepszy {lep}/{len(sel)}, gorszy {gor}/{len(sel)}, "
                f"mediana różnicy {np.median([t[5] for t, _ in sel]):+.3f}")
            for t, q in sel:
                if q < 0.05 and t[5] < 0:
                    log(f"   GORSZY: {t[1]} {t[2]} {t[3]}: różnica {t[5]:+.3f}, p_Holm {q:.3g}")

    log("\n## W3. Artefakt stopnia: konfiguracje, w których P@50 „stopien” >= ppr_0.5")
    for p in warianty:
        sel = [x for x in art if x[0] == nazwa(p)]
        zle = [x for x in sel if x[4]]
        log(f"{nazwa(p):<24} {len(zle)}/{len(sel)}; maks. P@50 stopnia {max(x[5] for x in sel):.2f}")
        for x in zle:
            log(f"   {x[1]} {x[2]} {x[3]}: stopień {x[5]:.2f} vs ppr_0.5 {x[6]:.2f}")

    log("\n## W4. Jakość ziaren: Spearman(stopień ziarna w Conti, P@50), 1 losowe ziarno, „cala”, ppr_0.5")
    for p in baza + warianty:
        rows = [r for r in wczytaj(p) if r["scenariusz"] == "cala" and r["ziarna"] == "los1" and r["metoda"] == "ppr_0.5"]
        for wid in sorted({r["widocznosc"] for r in rows}):
            rr = [r for r in rows if r["widocznosc"] == wid]
            rho, pv = spearmanr([float(r["st_ziaren_sr"]) for r in rr], [float(r["p50"]) for r in rr])
            log(f"{nazwa(p):<24}{wid:<7} rho {rho:+.2f} (p {pv:.2g}, n {len(rr)})")
    out.close()


if __name__ == "__main__":
    main()
