"""Podsumowanie E6 przez protokół (scripts/e6_protokol.py): na ustawienie (forum × odwzorowanie × widoczność ×
scenariusz) — ile powtórzeń w ogóle daje jednostkę E2b (≥ 2 aktorów z etykietą na forum), średni wynik i przedział
2,5–97,5 percentyla po powtórzeniach, odsetek powtórzeń istotnych (α = 0,05; test warunkowy runnera — to „moc”
protokołu w tym ustawieniu), wynik przy szumie f = 0,2, osiągalność ukrytych person; porównanie PPR α = 0,5 z innymi
metodami (różnica PPR − metoda; odsetek powtórzeń z istotną przewagą / porażką PPR, p dwustronne bez korekty —
każde powtórzenie to osobny eksperyment).

Użycie:
    python -I -X utf8 scripts/e6_protokol_podsumuj.py dane/conti/e6p_podsumowanie.txt dane/conti/e6p_rutor_los.csv …
"""
import csv, sys
from collections import defaultdict
import numpy as np

METODY = ["ppr0.5", "ppr0.85", "ppr0.85_st", "wspolni", "najkrotsza", "stopien", "losowa"]
ALFA = 0.05


def f(x):
    return float(x) if x not in ("", None) else np.nan


def tabela_zbiorcza(gr, por, klucz):
    """Jedna linia na ustawienie: PPR α = 0,5, najkrótsza ścieżka (SP), stopień (st)."""
    out = ["TABELA ZBIORCZA — jedn: odsetek powtórzeń z jednostką E2b; bl: bloków (aktorów z etykietą) średnio;",
           "wiez: ukryte persony z bezpośrednią więzią z ziarnem; ist: odsetek powtórzeń z p < 0,05; szum: istotne po",
           "najgorszym szumie f = 0,2; PPR−SP lep/gor: odsetek powtórzeń z istotną przewagą / porażką PPR (dwustronnie)",
           f"{'forum':<9}{'odwz':<10}{'scen':<6}{'q':<5}{'jedn':>5}{'bl':>5}{'wiez':>5} | {'PPR R50':>7}{'ist':>5}"
           f"{'AUC':>6}{'ist':>5}{'szum':>5} | {'SP R50':>7}{'ist':>5} | {'st AUC':>6}{'ist':>5} | PPR−SP R50 lep/gor   AUC lep/gor"]
    for k in sorted(gr, key=lambda k: (k[0] != "rutor", k[1] != "los", k[2] != "cala", -float(k[3][1:]))):
        ws = gr[k]
        powt = {w["powt"] for w in ws}
        jd = {w["powt"] for w in ws if w["jednostka"] == "1"}
        g = lambda m: [w for w in ws if w["metoda"] == m]
        pp, sp, st = g("ppr0.5"), g("najkrotsza"), g("stopien")
        lin = f"{k[0]:<9}{k[1]:<10}{k[2]:<6}{k[3]:<5}{len(jd) / len(powt):>5.0%}"
        if not pp:
            out.append(lin)
            continue
        m = lambda v, c: np.nanmean([f(w[c]) for w in v])
        ist = lambda v, c: np.mean([f(w[c]) < ALFA for w in v])
        cs = [c for c in por if klucz(c) == k and {c["a"], c["b"]} == {"ppr0.5", "najkrotsza"}]
        zn = lambda c: 1.0 if c["a"] == "ppr0.5" else -1.0
        lg = lambda c_: (np.mean([(f(c["p_" + c_]) < ALFA) and zn(c) * f(c["roznica_" + c_]) > 0 for c in cs]),
                         np.mean([(f(c["p_" + c_]) < ALFA) and zn(c) * f(c["roznica_" + c_]) < 0 for c in cs]))
        (a, b), (c2, d) = lg("R@50"), lg("AUC")
        out.append(lin + f"{m(pp, 'bloki'):>5.1f}{m(pp, 'wiez_z_ziarnem'):>5.0%} | {m(pp, 'R@50'):>7.3f}"
                   f"{ist(pp, 'p_R@50'):>5.0%}{m(pp, 'AUC'):>6.3f}{ist(pp, 'p_AUC'):>5.0%}{ist(pp, 'szum02_p'):>5.0%} | "
                   f"{m(sp, 'R@50'):>7.3f}{ist(sp, 'p_R@50'):>5.0%} | {m(st, 'AUC'):>6.3f}{ist(st, 'p_AUC'):>5.0%} | "
                   f"{a:>7.0%}/{b:<4.0%}        {c2:>4.0%}/{d:<4.0%}")
    return out


def main():
    wyj, pliki = sys.argv[1], sys.argv[2:]
    wiersze, por = [], []
    for p in pliki:
        wiersze += list(csv.DictReader(open(p, encoding="utf-8")))
        por += list(csv.DictReader(open(p.replace(".csv", "_porownania.csv"), encoding="utf-8")))
    klucz = lambda w: (w["forum"], w["odwzorowanie"], w["scenariusz"], w["widocznosc"])
    gr = defaultdict(list)
    for w in wiersze:
        gr[klucz(w)].append(w)
    out = ["E6 przez protokół oceny v0 — podsumowanie (R@k: czułość w top-k ukrytego aktora, „pomiń jednego aktora”",
           "na członkach Conti z etykietą; p: test warunkowy runnera; „istotne” = odsetek powtórzeń z p < 0,05)", ""]
    out += tabela_zbiorcza(gr, por, klucz) + [""]
    for k in sorted(gr):
        ws = gr[k]
        powt = {w["powt"] for w in ws}
        z_jedn = {w["powt"] for w in ws if w["jednostka"] == "1"}
        et = np.mean([f(w["etykiet_na_forum"]) for w in ws if w["metoda"] in ("", "ppr0.5")])
        out.append(f"== {k[0]} | odwzorowanie {k[1]} | {k[2]} | widoczność {k[3]}: powtórzeń {len(powt)}, "
                   f"z jednostką E2b {len(z_jedn)} ({len(z_jedn) / len(powt):.0%}); etykiet na forum średnio {et:.1f}")
        if not z_jedn:
            out.append("")
            continue
        bl = np.mean([f(w["bloki"]) for w in ws if w["metoda"] == "ppr0.5"])
        osi = np.mean([f(w["osiagalne"]) for w in ws if w["metoda"] == "ppr0.5"])
        wz = np.mean([f(w["wiez_z_ziarnem"]) for w in ws if w["metoda"] == "ppr0.5"])
        out.append(f"   bloków średnio {bl:.1f}; ukrytych person osiągalnych z ziaren {osi:.0%}, z bezpośrednią więzią "
                   f"z ziarnem {wz:.0%}")
        out.append(f"   {'metoda':<12}{'R@10':>7}{'R@50':>7}{'[2,5–97,5%]':>15}{'AUC':>7}{'istotne R@50':>14}"
                   f"{'istotne AUC':>13}{'R@50 szum':>11}{'istotne szum':>14}")
        for m in METODY:
            v = [w for w in ws if w["metoda"] == m]
            if not v:
                continue
            r50 = np.array([f(w["R@50"]) for w in v])
            sz_p = np.array([f(w["szum02_p"]) for w in v])
            out.append(f"   {m:<12}{np.mean([f(w['R@10']) for w in v]):>7.3f}{r50.mean():>7.3f}"
                       f"{f'[{np.percentile(r50, 2.5):.2f}–{np.percentile(r50, 97.5):.2f}]':>15}"
                       f"{np.mean([f(w['AUC']) for w in v]):>7.3f}"
                       f"{np.mean([f(w['p_R@50']) < ALFA for w in v]):>14.0%}"
                       f"{np.mean([f(w['p_AUC']) < ALFA for w in v]):>13.0%}"
                       f"{np.nanmean([f(w['szum02_R@50']) for w in v]):>11.3f}"
                       f"{np.mean(np.nan_to_num(sz_p, nan=1.0) < ALFA):>14.0%}")
        pk = [w for w in por if klucz(w) == k]
        if pk:
            out.append("   PPR α = 0,5 vs metoda (różnica PPR − metoda; odsetek powtórzeń: PPR istotnie lepszy / gorszy)")
            for m in METODY[1:]:
                v = [w for w in pk if m in (w["a"], w["b"])]
                if not v:
                    continue
                zn = lambda w: 1.0 if w["a"] == "ppr0.5" else -1.0
                for met in ("R@50", "AUC"):
                    d = np.array([zn(w) * f(w[f"roznica_{met}"]) for w in v])
                    p = np.array([f(w[f"p_{met}"]) for w in v])
                    out.append(f"     {m:<12}{met:<5} różnica {d.mean():+.3f}; lepszy {np.mean((p < ALFA) & (d > 0)):.0%}, "
                               f"gorszy {np.mean((p < ALFA) & (d < 0)):.0%}")
        out.append("")
    open(wyj, "w", encoding="utf-8").write("\n".join(out) + "\n")
    print("\n".join(out))


if __name__ == "__main__":
    main()
