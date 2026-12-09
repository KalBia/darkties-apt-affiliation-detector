"""Budowa listy ziaren (pseudonimy z atrybucji urzędowej DOJ) z trzech tabel etykiet — W0.2.

Użycie:
    python -I -X utf8 scripts/ziarna_buduj.py dane/doj_2026-11-17/doj_kandydaci.json dane/ziarna dane/ziarna/ziarna_v0.csv

Wejścia (katalog z tabelami etykiet; w repozytorium: inputs/):
- etykiety_grupy.csv   grupa_id, nazwa, typ (finansowa | panstwowa | mieszana), kategoria (apt | wspolpraca | poza —
                       D15: A w klasie pozytywnej, B w klasie jako L2, C poza klasą; czyta ją generator podziałów,
                       lista ziaren jej nie zawiera), attck (ID grupy w MITRE ATT&CK), uwagi
- etykiety_aktorzy.csv aktor_id, opis (rola, BEZ nazwisk), zrodlo_powiazania (dokument łączący aliasy jednej osoby)
- etykiety_aliasy.csv  alias, aktor_id, grupa_id, poziom (L1|L2|L3), tier (gold|silver|bronze), kanal (forum lub
                       inny kanał, w którym alias jest udokumentowany; puste = nieznany), dokument, strona,
                       data_publiczna, uwagi
- doj_kandydaci.json   wynik scripts/doj_sweep.py; pseudonimy Infraud i GozNym dodawane automatycznie (tylko
                       jednowyrazowe — bez imion i nazwisk), każdy jako osobny aktor.
- opcjonalnie <katalog>/nazwiska_kontrola.txt — lista nazwisk (jedno w wierszu), których nie wolno wpisywać w kolumny
  opisowe (opis, uwagi, dokument, zrodlo_powiazania). Plik trzymamy TYLKO w danych lokalnych, nie w repozytorium; gdy go
  nie ma, ta kontrola jest pomijana.

Wyjście: ziarna_v0.csv — kolumny jak dotąd (nick, grupa, typ_grupy, poziom, tier, zrodlo, data_publiczna) + aktor_id,
grupa_id. Błędy walidacji przerywają budowę (kod 2) i nic nie jest zapisywane.
"""
import csv, json, os, re, sys

TYPY = {"finansowa", "panstwowa", "mieszana"}
KATEGORIE = {"apt", "wspolpraca", "poza"}
POZIOMY = {"L1", "L2", "L3"}
TIERY = {"gold", "silver", "bronze"}
KOL = {"etykiety_grupy.csv": ["grupa_id", "nazwa", "typ", "kategoria", "attck", "uwagi"],
       "etykiety_aktorzy.csv": ["aktor_id", "opis", "zrodlo_powiazania"],
       "etykiety_aliasy.csv": ["alias", "aktor_id", "grupa_id", "poziom", "tier", "kanal", "dokument", "strona",
                               "data_publiczna", "uwagi"]}
POLA = ["nick", "grupa", "typ_grupy", "poziom", "tier", "zrodlo", "data_publiczna", "aktor_id", "grupa_id"]
AUTO = {"infraud": ("Thirty-six Defendants", "2018-02-07", "komunikat DOJ 2018-02-07"),
        "goznym": ("GozNym", "2019-05-16", "komunikat DOJ 2019-05-16")}


def wczytaj(katalog, nazwa, bledy):
    sciezka = os.path.join(katalog, nazwa)
    # utf-8-sig: akceptuje znak BOM, który dopisują Excel i PowerShell 5.1 przy zapisie
    r = csv.DictReader(open(sciezka, encoding="utf-8-sig"))
    if r.fieldnames != KOL[nazwa]:
        bledy.append(f"{nazwa}: kolumny {r.fieldnames}, oczekiwane {KOL[nazwa]}")
        return []
    return [{k: (v or "").strip() for k, v in w.items()} for w in r]


def main():
    src_json, katalog, out_csv = sys.argv[1:4]
    bledy = []
    grupy = wczytaj(katalog, "etykiety_grupy.csv", bledy)
    aktorzy = wczytaj(katalog, "etykiety_aktorzy.csv", bledy)
    aliasy = wczytaj(katalog, "etykiety_aliasy.csv", bledy)
    if bledy:  # złe nagłówki — dalsze kontrole dałyby tylko błędy pochodne
        print("BŁĘDY WALIDACJI (nic nie zapisano):")
        for b in bledy:
            print("  -", b)
        sys.exit(2)
    G = {g["grupa_id"]: g for g in grupy}
    A = {a["aktor_id"]: a for a in aktorzy}
    if len(G) != len(grupy):
        bledy.append("etykiety_grupy.csv: powtórzony grupa_id")
    if len(A) != len(aktorzy):
        bledy.append("etykiety_aktorzy.csv: powtórzony aktor_id")
    for g in grupy:
        if g["typ"] not in TYPY:
            bledy.append(f"grupa {g['grupa_id']}: typ '{g['typ']}' spoza {sorted(TYPY)}")
        if g["kategoria"] not in KATEGORIE:
            bledy.append(f"grupa {g['grupa_id']}: kategoria '{g['kategoria']}' spoza {sorted(KATEGORIE)}")
    uzyci, klucze = set(), set()
    for i, a in enumerate(aliasy, start=2):
        if not a["alias"]:
            bledy.append(f"aliasy w. {i}: pusty alias")
        if a["aktor_id"] not in A:
            bledy.append(f"aliasy w. {i} ({a['alias']}): nieznany aktor_id '{a['aktor_id']}'")
        if a["grupa_id"] not in G:
            bledy.append(f"aliasy w. {i} ({a['alias']}): nieznany grupa_id '{a['grupa_id']}'")
        if a["poziom"] not in POZIOMY:
            bledy.append(f"aliasy w. {i} ({a['alias']}): poziom '{a['poziom']}' spoza {sorted(POZIOMY)}")
        if a["tier"] not in TIERY:
            bledy.append(f"aliasy w. {i} ({a['alias']}): tier '{a['tier']}' spoza {sorted(TIERY)}")
        if not a["dokument"] or not a["data_publiczna"]:
            bledy.append(f"aliasy w. {i} ({a['alias']}): brak dokumentu albo daty publicznej")
        k = (a["alias"].lower(), a["grupa_id"])
        if k in klucze:
            bledy.append(f"aliasy w. {i}: powtórzony alias '{a['alias']}' w grupie {a['grupa_id']}")
        klucze.add(k)
        uzyci.add(a["aktor_id"])
    bez = sorted(set(A) - uzyci)
    if bez:
        bledy.append(f"aktorzy bez żadnego aliasu: {bez}")
    kontrola = os.path.join(katalog, "nazwiska_kontrola.txt")
    if os.path.exists(kontrola):
        nazw = [n.strip() for n in open(kontrola, encoding="utf-8") if n.strip()]
        opisowe = [(f"aktor {a['aktor_id']}", a["opis"] + " " + a["zrodlo_powiazania"]) for a in aktorzy] + \
                  [(f"alias {a['alias']}", " ".join((a["uwagi"], a["dokument"], a["kanal"]))) for a in aliasy] + \
                  [(f"grupa {g['grupa_id']}", g["nazwa"] + " " + g["uwagi"]) for g in grupy]
        for gdzie, tekst in opisowe:
            for n in nazw:
                if re.search(rf"\b{re.escape(n)}\b", tekst, re.I):
                    bledy.append(f"{gdzie}: nazwisko z listy kontrolnej w kolumnie opisowej")
        print(f"kontrola nazwisk: {len(nazw)} na liście")
    else:
        print("kontrola nazwisk: pominięta (brak nazwiska_kontrola.txt)")
    if bledy:
        print("BŁĘDY WALIDACJI (nic nie zapisano):")
        for b in bledy:
            print("  -", b)
        sys.exit(2)

    out = []
    for a in aliasy:
        g = G[a["grupa_id"]]
        zr = a["dokument"] + (f" s. {a['strona']}" if a["strona"] else "") + (f"; {a['kanal']}" if a["kanal"] else "")
        out.append({"nick": a["alias"], "grupa": g["nazwa"], "typ_grupy": g["typ"], "poziom": a["poziom"],
                    "tier": a["tier"], "zrodlo": zr, "data_publiczna": a["data_publiczna"],
                    "aktor_id": a["aktor_id"], "grupa_id": a["grupa_id"]})
    for c in json.load(open(src_json, encoding="utf-8")):
        for gid, (fraza, data, zr) in AUTO.items():
            if fraza.lower() in c["title"].lower():
                if gid not in G:
                    print(f"BŁĄD: brak grupy '{gid}' w etykiety_grupy.csv")
                    sys.exit(2)
                nicks = {re.sub(r"[,;.]+$", "", x).strip() for x in c["aliases"]}
                for n in sorted(x for x in nicks if x and " " not in x):
                    if (n.lower(), gid) in klucze:
                        continue
                    klucze.add((n.lower(), gid))
                    out.append({"nick": n, "grupa": G[gid]["nazwa"], "typ_grupy": G[gid]["typ"], "poziom": "L3",
                                "tier": "gold", "zrodlo": zr, "data_publiczna": data,
                                "aktor_id": f"{gid}_{re.sub(r'[^a-z0-9]+', '_', n.lower()).strip('_')}",
                                "grupa_id": gid})
    with open(out_csv, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=POLA)
        w.writeheader()
        w.writerows(out)
    print(f"ziaren: {len(out)}; aktorów (z ręcznych): {len(A)}; grup: {len(G)}")


if __name__ == "__main__":
    main()
