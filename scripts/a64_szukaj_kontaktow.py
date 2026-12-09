"""A6.4 — most przez identyfikatory kontaktowe: szuka znanych ICQ / Jabber / e-mail w postach AZSecure.

Użycie:
    python -I -X utf8 scripts/a64_szukaj_kontaktow.py --azsecure dane/azsecure --baza dane/azsecure/azsecure.sqlite --kontakty dane/ziarna/kontakty_reczne.csv dane/ofac/ofac_cyber_kontakty.csv --wyj dane/azsecure/a64_kontakty.csv

Wejście:
- surowe zrzuty dane/azsecure/surowe/*/*.zip (członkowie wybierani jak w konwerterze — azsecure_kontakty.czlonkowie);
  przeszukiwane pola: flatcontent, contentwithhtmltag, signature, threadtitle;
- pliki identyfikatorów z kolumnami aktor_id, typ (icq / email / jabber), identyfikator, zrodlo (inne kolumny pomijane);
- opcjonalnie baza SQLite (daty postów z tabeli `daty`).

Dopasowanie:
- e-mail / Jabber: bez wielkości liter; „@” także jako encja HTML, [at], (at), {at}, „ at ”, kropka w domenie także
  jako encja, [dot], (dot); adresów ukrytych przez skrypt (np. „[email protected]” Cloudflare) nie da się znaleźć;
  granice: przed identyfikatorem nie może stać litera, cyfra, „.”, „_”, „-”; po nim — litera, cyfra, „_”, „-”;
- ICQ: cyfry z opcjonalnym separatorem (spacja, „-”) między cyframi, nie jako fragment dłuższej liczby; flaga
  `kontekst_icq` = w tym samym poście pada „icq”, „uin”, „ася”, „аська” (7–9 cyfr bywa przypadkowe).

Wypisuje i zapisuje WYŁĄCZNIE metadane: forum, autor, id posta, id wątku, data, pola z trafieniem, typ, identyfikator,
aktor_id, źródło, flaga kontekstu — bez fragmentów tekstu (zasada 2026-11-30, 02_ZASADY F).
"""
import argparse, csv, glob, io, os, pathlib, re, sqlite3, sys, zipfile
from collections import defaultdict

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from azsecure_do_sqlite import wiersze_csv, wiersze_sql  # noqa: E402
from azsecure_kontakty import czlonkowie, nazwa_forum  # noqa: E402

POLA = ["flatcontent", "contentwithhtmltag", "signature", "threadtitle"]
TYPY = {"icq", "email", "jabber"}
AT = r"\s*(?:@|&#64;|&#x40;|\[at\]|\(at\)|\{at\})\s*|\s+at\s+"
DOT = r"(?:\.|&#46;|\s*\[dot\]\s*|\s*\(dot\)\s*)"
KONTEKST_ICQ = re.compile(r"icq|\buin\b|\bаськ\w*|\bас(?:я|и|е|ю|ей)\b", re.I)  # ася/асю/аську… = ICQ potocznie


def wzorzec(typ, ident):
    """Wyrażenie regularne dla identyfikatora (patrz docstring modułu)."""
    if typ == "icq":
        cyfry = re.sub(r"\D", "", ident)
        return re.compile(r"(?<!\d)" + r"[-\s]?".join(cyfry) + r"(?!\d)")
    lok, dom = ident.lower().split("@", 1)
    dom_re = DOT.join(re.escape(c) for c in dom.split("."))
    return re.compile(r"(?<![\w.\-])" + re.escape(lok) + r"(?:" + AT + r")" + dom_re + r"(?![\w\-])", re.I)


def wstepny(typ, ident):
    """Tani filtr przed wyrażeniem regularnym: fragment, który musi wystąpić w tekście (małe litery)."""
    if typ == "icq":
        return re.sub(r"\D", "", ident)[:3]
    return ident.lower().split("@", 1)[0]


def wczytaj_kontakty(pliki):
    kontakty = []
    for p in pliki:
        with open(p, encoding="utf-8-sig", newline="") as f:
            for r in csv.DictReader(f):
                typ, ident = r["typ"].strip().lower(), r["identyfikator"].strip()
                if typ not in TYPY:
                    raise SystemExit(f"{p}: nieznany typ {typ!r}")
                kontakty.append({"aktor_id": r.get("aktor_id", "").strip(), "typ": typ, "identyfikator": ident,
                                 "zrodlo": r.get("zrodlo", "").strip(), "re": wzorzec(typ, ident),
                                 "wst": wstepny(typ, ident)})
    return kontakty


def szukaj(katalog, kontakty):
    """Lista trafień: słowniki z metadanymi posta (bez tekstu)."""
    trafienia = []
    for zp in sorted(glob.glob(os.path.join(katalog, "surowe", "*", "*.zip"))):
        with zipfile.ZipFile(zp) as zf:
            for m in czlonkowie(zf):
                forum = nazwa_forum(m)
                fmt = "csv" if m.filename.lower().endswith(".csv") else "sql"
                n = 0
                with zf.open(m) as raw:
                    f = io.TextIOWrapper(raw, encoding="utf-8", errors="replace", newline="" if fmt == "csv" else None)
                    for r in (wiersze_csv(f) if fmt == "csv" else wiersze_sql(f)):
                        teksty = {p: str(r[p]) for p in POLA if r.get(p)}
                        if not teksty:
                            continue
                        male = {p: t.lower() for p, t in teksty.items()}
                        caly = " ".join(male.values())
                        for k in kontakty:
                            if k["wst"] not in caly:
                                continue
                            pola = [p for p, t in teksty.items() if k["wst"] in male[p] and k["re"].search(t)]
                            if pola:
                                n += 1
                                trafienia.append({
                                    "forum": forum, "autor": r.get("authorname"), "post_id": r.get("postid"),
                                    "thread_id": r.get("threadid"), "pola": "+".join(pola), "typ": k["typ"],
                                    "identyfikator": k["identyfikator"], "aktor_id": k["aktor_id"], "zrodlo": k["zrodlo"],
                                    "kontekst_icq": int(bool(KONTEKST_ICQ.search(caly))) if k["typ"] == "icq" else ""})
                print(f"{forum:16s} {fmt}: trafień {n}", flush=True)
    return trafienia


def dodaj_daty(trafienia, baza):
    con = sqlite3.connect(pathlib.Path(baza).resolve().as_uri() + "?mode=ro", uri=True)
    try:
        for t in trafienia:
            w = con.execute("SELECT d.data_iso FROM posty p LEFT JOIN daty d ON d.rid = p.rowid "
                            "WHERE p.forum=? AND p.author=? AND p.post_id=?", (t["forum"], t["autor"], t["post_id"])).fetchone()
            t["data"] = (w[0] if w else None) or ""
    finally:
        con.close()


KOL = ["forum", "autor", "post_id", "thread_id", "data", "pola", "typ", "identyfikator", "aktor_id", "zrodlo", "kontekst_icq"]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--azsecure", required=True)
    ap.add_argument("--kontakty", nargs="+", required=True)
    ap.add_argument("--wyj", required=True)
    ap.add_argument("--baza")
    a = ap.parse_args()
    kontakty = wczytaj_kontakty(a.kontakty)
    print(f"identyfikatorów: {len(kontakty)} (z aktor_id: {sum(bool(k['aktor_id']) for k in kontakty)})")
    trafienia = szukaj(a.azsecure, kontakty)
    if a.baza:
        dodaj_daty(trafienia, a.baza)
    with open(a.wyj, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, KOL, extrasaction="ignore", lineterminator="\n")
        w.writeheader()
        for t in sorted(trafienia, key=lambda t: (t["identyfikator"], t["forum"], str(t["autor"]).lower(), str(t.get("data")))):
            w.writerow({k: t.get(k, "") for k in KOL})
    # podsumowanie: identyfikator -> (forum, autor) -> liczba postów, daty, pola
    grup = defaultdict(list)
    for t in trafienia:
        grup[(t["identyfikator"], t["aktor_id"], t["forum"], t["autor"])].append(t)
    autorzy_ident = defaultdict(set)
    for (ident, _, forum, autor) in grup:
        autorzy_ident[ident].add((forum, autor))
    print(f"trafień (post × identyfikator): {len(trafienia)}; par (identyfikator, konto): {len(grup)}")
    for (ident, akt, forum, autor), ts in sorted(grup.items(), key=lambda x: (x[0][0], x[0][2], str(x[0][3]))):
        daty = sorted(t.get("data", "") for t in ts if t.get("data"))
        pola = sorted({p for t in ts for p in t["pola"].split("+")})
        ktx = sum(1 for t in ts if t["kontekst_icq"] == 1)
        print(f"  {ident} [{akt or 'spoza etykiet'}] @ {forum}:{autor} — postów {len(ts)}, "
              f"daty {daty[0][:10] if daty else '?'}…{daty[-1][:10] if daty else '?'}, pola {pola}, "
              f"kont z tym identyfikatorem {len(autorzy_ident[ident])}" + (f", z kontekstem ICQ {ktx}" if ts[0]["typ"] == "icq" else ""))
    print(f"-> {a.wyj}")


if __name__ == "__main__":
    main()
