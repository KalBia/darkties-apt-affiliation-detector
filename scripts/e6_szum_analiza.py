"""Analiza E6 część 2 — szum ziaren (wyniki scripts/e6_szum_ziaren.py; raport część 2 §4).

Użycie:
    python -I -X utf8 scripts/e6_szum_analiza.py dane/conti/e6_szum_analiza.txt dane/conti/e6_szum_rutor_los.csv dane/conti/e6_szum_antichat_los.csv dane/conti/e6_szum_rutor_aktywnosc.csv dane/conti/e6_szum_antichat_aktywnosc.csv

Analizy ustalone PRZED obejrzeniem pełnych wyników (2026-11-28; C7). „Najgorszy” = gorszy z dwóch wariantów szumu
(los_na_los, centr_na_hub) w danym warunku — przybliżenie najgorszego przypadku z DP 4.6.
  S1. Poziom: średnie P@50 PPR α = 0,5 (i najkrótszej ścieżki) bez szumu i z szumem r = ceil(f·k), f ∈ {0,1; 0,2; 0,4};
      sparowana różnica względem „brak” (te same powtórzenia); dla każdego warunku wariant gorszy.
  S2. Wniosek „ranking lepszy niż losowy”: odsetek powtórzeń z p hipergeometrycznym P@50 < 0,05 (PPR α = 0,5) —
      bez szumu i w wariancie gorszym.
  S3. Wniosek „PPR α = 0,5 nie gorszy od najkrótszej ścieżki”: różnica P@50 sparowana w każdym warunku z szumem
      (r > 0, oba warianty), test permutacyjny ze zmianą znaków (e6_analiza.perm_test, 20 000), Holm; RODZINA =
      wszystkie te porównania we wszystkich plikach.
  S4. Wniosek „centralne ziarna lepsze od losowych”: P@50 doj_role4 vs los5 przy r = 1 (jedno błędne ziarno; f 0,25 vs
      0,2), wariant gorszy — opisowo (różne k, niesparowane).
"""
import csv, os, sys
from collections import defaultdict
import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from e6_analiza import perm_test, holm, SEED  # noqa: E402

PPR, BASE = "ppr_0.5", "najkr_sciezka"


def nazwa(p):
    return os.path.basename(p).replace(".csv", "").replace("e6_szum_", "")


def main():
    wyj, pliki = sys.argv[1], sys.argv[2:]
    out = open(wyj, "w", encoding="utf-8")

    def log(*x):
        s = " ".join(str(y) for y in x)
        print(s, flush=True)
        out.write(s + "\n")

    rng = np.random.default_rng(SEED)
    testy = []
    for plik in pliki:
        d = defaultdict(dict)  # (wid, ziarna, r, wariant, metoda) -> {powt: (p50, pval)}
        for r in csv.DictReader(open(plik, encoding="utf-8")):
            pv = float(r["pval50"]) if r["pval50"] not in ("", "nan") else np.nan
            d[(r["widocznosc"], r["ziarna"], int(r["r"]), r["wariant"], r["metoda"])][int(r["powt"])] = (float(r["p50"]), pv)
        konf = sorted({(k[0], k[1]) for k in d}, key=lambda x: (x[1], -float(x[0][1:])))
        log(f"\n### {nazwa(plik)}")
        log("S1/S2: P@50 PPR α=0,5 [najkr. ścieżka]; Δ = sparowana różnica vs brak szumu; istotne = odsetek powtórzeń z p < 0,05")
        for wid, zi in konf:
            b = d[(wid, zi, 0, "brak", PPR)]
            bb = d[(wid, zi, 0, "brak", BASE)]
            ist0 = np.mean([v[1] < 0.05 for v in b.values()])
            log(f"{zi:<10}{wid:<6} brak: {np.mean([v[0] for v in b.values()]):.2f} "
                f"[{np.mean([v[0] for v in bb.values()]):.2f}], istotne {ist0:.2f}")
            for r in sorted({k[2] for k in d if k[0] == wid and k[1] == zi and k[2] > 0}):
                kom = []
                gorszy = None
                for w in ("los_na_los", "centr_na_hub"):
                    x = d.get((wid, zi, r, w, PPR))
                    if not x:
                        continue
                    rep = sorted(set(x) & set(b))
                    sr = np.mean([x[i][0] for i in rep])
                    delta = np.mean([x[i][0] - b[i][0] for i in rep])
                    ist = np.mean([x[i][1] < 0.05 for i in rep])
                    xb = d[(wid, zi, r, w, BASE)]
                    kom.append(f"{w}: {sr:.2f} [{np.mean([v[0] for v in xb.values()]):.2f}] Δ {delta:+.2f} ist {ist:.2f}")
                    if gorszy is None or sr < gorszy[0]:
                        gorszy = (sr, w, ist)
                    dd = [x[i][0] - xb[i][0] for i in sorted(set(x) & set(xb))]
                    testy.append((nazwa(plik), wid, zi, r, w, float(np.mean(dd)), perm_test(dd, rng)))
                k = {"los5": 5, "los10": 10, "doj_role4": 4, "doj10": 10}.get(zi, 0)
                log(f"   r {r} (f {r / k:.2f}): " + "; ".join(kom) + f"  → najgorszy {gorszy[1]} {gorszy[0]:.2f}")

        log("\nS4: doj_role4 vs los5 przy r = 1 (gorszy wariant), P@50 PPR α=0,5")
        for wid in sorted({k[0] for k in d}, key=lambda x: -float(x[1:])):
            wyn = {}
            for zi in ("doj_role4", "los5"):
                vals = [np.mean([v[0] for v in d[(wid, zi, 1, w, PPR)].values()]) for w in ("los_na_los", "centr_na_hub")
                        if (wid, zi, 1, w, PPR) in d]
                wyn[zi] = min(vals) if vals else np.nan
            log(f"{wid:<6} doj_role4 {wyn['doj_role4']:.2f} vs los5 {wyn['los5']:.2f}")

    adj = holm([t[-1] for t in testy])
    log(f"\n## S3. PPR α=0,5 vs najkrótsza ścieżka pod szumem — sparowane, Holm na {len(testy)} testów")
    for plik in pliki:
        sel = [(t, q) for t, q in zip(testy, adj) if t[0] == nazwa(plik)]
        lep = sum(1 for t, q in sel if q < 0.05 and t[5] > 0)
        gor = sum(1 for t, q in sel if q < 0.05 and t[5] < 0)
        log(f"{nazwa(plik):<20} lepszy {lep}/{len(sel)}, gorszy {gor}/{len(sel)}, mediana różnicy "
            f"{np.median([t[5] for t, _ in sel]):+.3f}")
        for t, q in sel:
            if q < 0.05 and t[5] < 0:
                log(f"   GORSZY: {t[1]} {t[2]} r {t[3]} {t[4]}: {t[5]:+.3f}, p_Holm {q:.3g}")
    out.close()


if __name__ == "__main__":
    main()
