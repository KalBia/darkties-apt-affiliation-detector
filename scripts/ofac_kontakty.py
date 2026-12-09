"""Adresy e-mail z wpisów listy sankcyjnej OFAC SDN (programy CYBER) — identyfikatory do mostu kontaktowego (A6.4).

Użycie:
    python -I -X utf8 scripts/ofac_kontakty.py dane/ofac/surowe dane/ziarna/etykiety_aliasy.csv dane/ofac/ofac_cyber_kontakty.csv

Wejście: pliki OFAC SDN.CSV, ALT.CSV, SDN_COMMENTS.CSV (bez nagłówków; format „legacy CSV” OFAC:
SDN.CSV = ent_num, SDN_Name, SDN_Type, Program, Title, Call_Sign, Vess_type, Tonnage, GRT, Vess_flag, Vess_owner,
Remarks; ALT.CSV = ent_num, alt_num, alt_type, alt_name, alt_remarks; SDN_COMMENTS.CSV = ent_num, ciąg dalszy Remarks).
Pusta wartość w plikach OFAC to „-0- ”.

Bierze wpisy, których program zawiera „CYBER”. Pseudonimy = alt_name z ALT.CSV oraz „a.k.a. 'X'” z uwag
(tam OFAC trzyma pseudonimy internetowe, np. TrickBot 2023); e-maile = „Email Address …” z uwag.
Pseudonim dopasowany do aliasu z etykiet (bez wielkości liter) daje aktor_id. Nazwisk nie wypisuje (zasada projektu:
aktor bez nazwiska); na ekran liczby oraz aktor_id z e-mailami dopasowanych wpisów.
Alias wspólny kilku aktorom rozstrzyga liczba pseudonimów wpisu przypisanych każdemu z nich (`[Predykcja]`, reguła
własna). Wpisy bez dopasowania też trafiają do wyniku (aktor_id puste) — to sankcjonowani aktorzy spoza etykiet.
Wynik: ent_num, aktor_id, aliasy_dopasowane, typ, identyfikator, zrodlo.
"""
import csv, os, re, sys
from collections import defaultdict

EMAIL = re.compile(r"Email Address\s+([^\s;,]+@[^\s;,]+)", re.I)
AKA_UWAGI = re.compile(r"a\.k\.a\.\s+'([^']+)'", re.I)
PUSTE = "-0-"


def czytaj(sciezka):
    with open(sciezka, encoding="utf-8", errors="replace", newline="") as f:
        for r in csv.reader(f):
            if r and r[0].strip().isdigit():
                yield [c.strip() for c in r]


def wartosc(s):
    return "" if s.strip() == PUSTE else s.strip()


def wpisy_cyber(katalog):
    """ent_num -> {'uwagi': tekst, 'aka': set} dla programów CYBER."""
    wpisy = {}
    for r in czytaj(os.path.join(katalog, "SDN.CSV")):
        if len(r) >= 12 and "CYBER" in r[3].upper():
            wpisy[r[0]] = {"uwagi": wartosc(r[11]), "aka": set()}
    for r in czytaj(os.path.join(katalog, "SDN_COMMENTS.CSV")):
        if r[0] in wpisy and len(r) >= 2:
            wpisy[r[0]]["uwagi"] += " " + wartosc(r[1])
    for r in czytaj(os.path.join(katalog, "ALT.CSV")):
        if r[0] in wpisy and len(r) >= 4 and wartosc(r[3]):
            wpisy[r[0]]["aka"].add(wartosc(r[3]))
    for w in wpisy.values():  # pseudonimy („słabe aka”) OFAC trzyma w uwagach: a.k.a. 'Mushroom'
        w["aka"] |= set(AKA_UWAGI.findall(w["uwagi"]))
    return wpisy


def main():
    katalog, aliasy_plik, wyj = sys.argv[1], sys.argv[2], sys.argv[3]
    alias_do_aktora = defaultdict(set)
    with open(aliasy_plik, encoding="utf-8-sig", newline="") as f:
        for r in csv.DictReader(f):
            alias_do_aktora[r["alias"].strip().lower()].add(r["aktor_id"])
    wpisy = wpisy_cyber(katalog)
    wiersze, z_emailem, dopasowane = [], 0, 0
    for ent, w in sorted(wpisy.items(), key=lambda x: int(x[0])):
        maile = sorted({m.rstrip(".").lower() for m in EMAIL.findall(w["uwagi"])})
        glosy, trafione = defaultdict(int), set()
        for a in w["aka"]:
            for akt in alias_do_aktora.get(a.lower(), ()):
                glosy[akt] += 1
                trafione.add(a)
        # alias wspólny dwóm aktorom (np. „Bentley”): wygrywa aktor z największą liczbą pseudonimów tego wpisu
        aktorzy = {a for a, g in glosy.items() if g == max(glosy.values())} if glosy else set()
        z_emailem += bool(maile)
        dopasowane += bool(aktorzy)
        for m in maile:
            wiersze.append([ent, ";".join(sorted(aktorzy)), ";".join(sorted(trafione)), "email", m,
                            f"OFAC SDN wpis {ent}"])
        if aktorzy:
            print(f"  wpis {ent}: aktor {sorted(aktorzy)} (pseudonimy {sorted(trafione)}), e-maili {len(maile)}: {maile}")
    print(f"wpisów CYBER: {len(wpisy)}, z e-mailem: {z_emailem}, dopasowanych do etykiet: {dopasowane}, "
          f"wierszy e-mail: {len(wiersze)}")
    with open(wyj, "w", encoding="utf-8", newline="") as f:
        csv.writer(f, lineterminator="\n").writerows([["ent_num", "aktor_id", "aliasy_dopasowane", "typ", "identyfikator", "zrodlo"]] + wiersze)
    print(f"-> {wyj}")


if __name__ == "__main__":
    main()
