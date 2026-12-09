"""Pola kontaktowe autorów (ICQ, e-mail, Jabber, Skype…) z surowych zrzutów AZSecure — metadane do łączenia kont (L1, A6.4).

Użycie:
    python -I -X utf8 scripts/azsecure_kontakty.py dane/azsecure dane/azsecure/autorzy_kontakty.csv

Zastępuje azsecure_icq.py (2026-11-28), który czytał tylko członków `.sql` archiwów i pomijał fora zapisane w CSV
(gotchy G19). Tu członkowie archiwów i nazwy forów są wybierane DOKŁADNIE jak w azsecure_do_sqlite.py (`.sql` i `.csv`,
przy duplikacie CSV; forum = nazwa pliku bez „posts”), więc nazwy forów zgadzają się z bazą i z modułem L1.

Z każdego wiersza bierze TYLKO autora i wartości kolumn kontaktowych; treść postów nie jest czytana do wyniku.
Na ekran: nazwy kolumn każdego zrzutu i liczby (wierszy, niepustych, różnych wartości, autorów) — bez wartości.
Wynik (plik na V:): forum, autor, kolumna, wartosc, postow.

Źródło metody: powiązanie person przez wspólny numer ICQ i e-mail — skarga FBI 2:22-mj-00829 (C.D. Cal.), s. 21–22
(dane/doj_akty/DanaBot_2025/danabot_1401361.pdf).
"""
import csv, glob, io, os, re, sys, zipfile
from collections import Counter, defaultdict

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))  # tryb -I nie dodaje katalogu skryptu do sys.path
from azsecure_do_sqlite import wiersze_csv, wiersze_sql  # noqa: E402

# kolumny kontaktowe rozpoznajemy po nazwie (małe litery); kolumny treści wykluczone jawnie
WZORZEC_KONTAKT = re.compile(r"icq|jabber|xmpp|mail|skype|msn|aim\b|yahoo|telegram|contact|\bqq\b|authorqq")
KOLUMNY_TRESCI = {"flatcontent", "contentwithhtmltag", "htmlcontent", "content_html", "contenthtml", "threadtitle"}
PUSTE = {None, "", "0", 0, "null", "NULL"}


def czlonkowie(zf):
    """Członkowie archiwum jak w azsecure_do_sqlite.main: .sql i .csv, a gdy ten sam zbiór jest w obu — tylko CSV."""
    czl = [m for m in zf.infolist() if m.filename.lower().endswith((".sql", ".csv"))]
    nazwy = {os.path.splitext(m.filename)[0] for m in czl if m.filename.lower().endswith(".csv")}
    return [m for m in czl if not (m.filename.lower().endswith(".sql") and os.path.splitext(m.filename)[0] in nazwy)]


def nazwa_forum(m):
    return os.path.splitext(os.path.basename(m.filename))[0].lower().replace("posts", "")


def kolumny_kontaktowe(kolumny):
    return [k for k in kolumny if k not in KOLUMNY_TRESCI and WZORZEC_KONTAKT.search(k)]


def przetworz(katalog):
    """Zwraca (licz[(forum, autor, kolumna, wartosc)] -> postow, raport: lista słowników na członka)."""
    licz, raport = Counter(), []
    for zp in sorted(glob.glob(os.path.join(katalog, "surowe", "*", "*.zip"))):
        with zipfile.ZipFile(zp) as zf:
            for m in czlonkowie(zf):
                forum = nazwa_forum(m)
                fmt = "csv" if m.filename.lower().endswith(".csv") else "sql"
                wpis = {"forum": forum, "czlonek": m.filename, "format": fmt, "wierszy": 0, "kolumny": [],
                        "kontaktowe": [], "niepuste": Counter(), "wartosci": defaultdict(set), "autorzy": defaultdict(set)}
                with zf.open(m) as raw:
                    f = io.TextIOWrapper(raw, encoding="utf-8", errors="replace", newline="" if fmt == "csv" else None)
                    for r in (wiersze_csv(f) if fmt == "csv" else wiersze_sql(f)):
                        if not wpis["kolumny"]:
                            wpis["kolumny"] = sorted(r)
                            wpis["kontaktowe"] = kolumny_kontaktowe(wpis["kolumny"])
                            if not wpis["kontaktowe"]:
                                break  # zrzut bez pól kontaktowych — reszta pliku niepotrzebna
                        wpis["wierszy"] += 1
                        autor = r.get("authorname")
                        for k in wpis["kontaktowe"]:
                            v = r.get(k)
                            if v in PUSTE or (isinstance(v, str) and not v.strip()):
                                continue
                            v = str(v).strip()
                            licz[(forum, autor, k, v)] += 1
                            wpis["niepuste"][k] += 1
                            wpis["wartosci"][k].add(v)
                            wpis["autorzy"][k].add(autor)
                raport.append(wpis)
    return licz, raport


def main():
    katalog, wyj = sys.argv[1], sys.argv[2]
    licz, raport = przetworz(katalog)
    for w in raport:
        print(f"== {w['forum']} ({w['format']}, {w['czlonek']}): kolumny kontaktowe {w['kontaktowe'] or 'BRAK'}")
        print(f"   wszystkie kolumny: {', '.join(w['kolumny'])}")
        for k in w["kontaktowe"]:
            print(f"   {k}: wierszy {w['wierszy']}, niepustych {w['niepuste'][k]}, różnych wartości "
                  f"{len(w['wartosci'][k])}, autorów z wartością {len(w['autorzy'][k])}", flush=True)
    with open(wyj, "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(["forum", "autor", "kolumna", "wartosc", "postow"])
        for (forum, autor, kol, v), n in sorted(licz.items(), key=lambda x: (x[0][0], str(x[0][1]).lower(), x[0][2], x[0][3])):
            w.writerow([forum, autor, kol, v, n])
    print(f"wierszy (forum, autor, kolumna, wartość): {len(licz)} -> {wyj}")


if __name__ == "__main__":
    main()
