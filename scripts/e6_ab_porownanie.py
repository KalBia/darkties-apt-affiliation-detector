"""A7 krok 5: E6 (wstrzyknięcie struktury Conti) z gospodarzem eve_b vs eve_ab (graf z cytatami) — porównanie P@50
z podsumowań e6_podsumuj.py. Wypisuje statystyki różnic i tabelę markdown na standardowe wyjście.

Użycie:
    python -I -X utf8 scripts/e6_ab_porownanie.py rutor dane/conti/e6_rutor_podsumowanie.txt dane/conti/e6_rutor_ab_podsumowanie.txt \
        antichat dane/conti/e6_antichat_podsumowanie.txt dane/conti/e6_antichat_ab_podsumowanie.txt
"""
import re, sys

WIERSZ = re.compile(r"(\S+)\s+(\S+)\s+(\S+)\s+(\S+)\s+([\d.]+)\s+([\d.]+) ±([\d.]+)\s+([\d.]+)\s+([\d.]+)")
WIERSZE = [("cala", w, z) for w in ("q1.0", "q0.5", "q0.2", "q0.1") for z in ("los5", "doj_role4")] + \
          [("los30", "q1.0", "los5"), ("los30", "q0.5", "los5")]
METODY = ("ppr_0.5", "najkr_sciezka", "wspolni_sasiedzi", "stopien")


def wczytaj(p):
    """(scenariusz, widoczność, ziarna, metoda) → (P@50, półszerokość 95% CI)."""
    d = {}
    for linia in open(p, encoding="utf-8"):
        m = WIERSZ.match(linia)
        if m:
            d[m.group(1, 2, 3, 4)] = (float(m.group(6)), float(m.group(7)))
    if not d:
        raise SystemExit(f"{p}: brak wierszy w formacie e6_podsumuj.py")
    return d


def main(argv):
    if len(argv) % 3 or not argv:
        raise SystemExit(__doc__)
    for i in range(0, len(argv), 3):
        forum, b, ab = argv[i], wczytaj(argv[i + 1]), wczytaj(argv[i + 2])
        wspolne = [k for k in b if k in ab]
        for met in METODY:
            r = [ab[k][0] - b[k][0] for k in wspolne if k[3] == met]
            poza = sum(1 for k in wspolne if k[3] == met and abs(ab[k][0] - b[k][0]) > b[k][1] + ab[k][1])
            print(f"{forum} {met}: wierszy {len(r)}, średnia różnica P@50 (ab−b) {sum(r) / len(r):+.3f}, "
                  f"min {min(r):+.3f}, max {max(r):+.3f}, różnica większa niż suma półszerokości CI: {poza}")
        print(f"\n**{forum}** — P@50 ± półszerokość 95% CI, gospodarz b → ab\n")
        print("| Scenariusz | Widoczność | Ziarna | " + " | ".join(METODY) + " |")
        print("|---|---|---|" + "---|" * len(METODY))
        for s, w, z in WIERSZE:
            kom = [f"{b[k][0]:.3f}±{b[k][1]:.3f} → {ab[k][0]:.3f}±{ab[k][1]:.3f}"
                   for k in ((s, w, z, met) for met in METODY)]
            print(f"| {s} | {w} | {z} | " + " | ".join(kom) + " |")
        print()


if __name__ == "__main__":
    main(sys.argv[1:])
