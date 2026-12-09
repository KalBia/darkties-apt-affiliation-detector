"""Testy modułu łączenia kont L1 v0 (l1_laczenie.py) na syntetycznej bazie. Uruchomienie:
    python -I -X utf8 scripts/test_l1.py
Wypisuje WSZYSTKO OK albo przerywa na pierwszym błędzie. Na końcu test mutacyjny: celowo psuje moduł i sprawdza,
że testy to wykrywają (zasada B2).
"""
import csv, math, os, re, sqlite3, subprocess, sys, tempfile

TU = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, TU)
import l1_laczenie as L  # noqa: E402

POLA_Z = ["nick", "grupa", "typ_grupy", "poziom", "tier", "zrodlo", "data_publiczna", "aktor_id", "grupa_id"]
ZIARNA = [("Грибник", "g1", "a_grib", ""), ("Bentley", "g1", "a_bent", ""), ("flint", "g2", "a_flint", ""),
          ("abcde", "g2", "a_abc", ""), ("Green", "g3", "a_green", ""), ("Boa", "g3", "a_boa", "2021"),
          ("Partial", "g3", "a_part", "2019"), ("user7", "g4", "a_user", ""),
          # G21 — fora ze slugiem
          ("Re3z@l", "g5", "a_rez", ""), ("Белый Флаг", "g5", "a_flag", ""), ("vinnu", "g5", "a_vin", ""),
          ("Julius Von", "g5", "a_jul", "")]
SLUG_FLAGA = "_25D0_2591_25D0_25B5_25D0_25BB_25D1_258B_25D0_25B9-_25D1_2584_25D0_25BB_25D0_25B01075;"  # Белый-флаг
# (forum, autor, daty postów)
KONTA = [("f1", "Gribnik", ["2015-01-01"]), ("f3", "Bentley", ["2016-01-01"]), ("f3", "Ben-tley", ["2016-02-01"]),
         ("f1", "Bеntley", ["2016-03-01"]),  # cyrylickie „е”
         ("f2", "b3ntl3y", ["2016-04-01"]), ("f2", "bentlee", ["2016-05-01"]), ("f1", "flint24", ["2014-01-01"]),
         ("f1", "abcdx", ["2014-01-01"]), ("f1", "green", ["2014-01-01"]), ("f2", "Green", ["2014-01-01"]),
         ("f3", "GREEN", ["2014-01-01"]), ("f1", "Boa", ["2019-05-01", "2019-06-01"]),
         ("f2", "Partial", ["2018-01-01", "2019-03-01", None])]
KONTA += [("f4", f"user{i}", ["2013-01-01"]) for i in range(300)]
KONTA += [("crackingarena", "re3z_2540l", ["2015-01-01"]), ("garage4hackers", SLUG_FLAGA, ["2015-01-01"]),
          ("garage4hackers", "quot-vinnu-quot", ["2015-01-01"]), ("crackingarena", "julius", ["2015-01-01"]),
          # te same zapisy na forum bez slugów — dekodowanie i ucięcie nie mogą tu działać
          ("f1", "re3z_2540l", ["2015-01-01"]), ("f1", "julius", ["2015-01-01"])]
OKNA = [("a_boa", "2019", "2020", "areszt (test)"), ("a_part", "2019-01-01", "2019-12-31", "areszt (test)")]


def swiat(kat):
    baza = os.path.join(kat, "t.sqlite")
    con = sqlite3.connect(baza)
    con.execute("CREATE TABLE posty (forum, post_id, thread_id, thread_title, subforum, author, author_join_date, "
                "author_membership, author_reputation, post_date_raw, post_seq, content_flat)")
    con.execute("CREATE TABLE daty (rid INTEGER PRIMARY KEY, data_iso TEXT, dokladnosc TEXT, wzgledna INTEGER)")
    for forum, autor, daty in KONTA:
        for i, d in enumerate(daty):
            cur = con.execute("INSERT INTO posty VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                              (forum, i, 1, "t", "dzial_" + forum, autor, "", "", "", d or "?", i, "x"))
            con.execute("INSERT INTO daty VALUES (?,?,?,?)",
                        (cur.lastrowid, (d + "T00:00:00") if d else None, "dzien" if d else None, 0))
    con.commit()
    con.close()
    zi = os.path.join(kat, "z.csv")
    with open(zi, "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(POLA_Z)
        for nick, g, a, pub in ZIARNA:
            w.writerow([nick, g, "finansowa", "L3", "gold", "test", pub, a, g])
    ogr = os.path.join(kat, "o.csv")
    with open(ogr, "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(["aktor_id", "od", "do", "zrodlo"])
        w.writerows(OKNA)
    return baza, zi, ogr


def testy():
    # klucze jednostkowe
    assert L.klucz_translit("Гриб") == "grib"
    assert L.klucz_homoglif("Bеntley") == "bentley" and L.norm_w11("Bеntley") != "bentley"
    assert L.klucz_leet("b3ntl3y") == "bentley" and L.klucz_leet("1234") == ""
    assert L.klucz_bez_cyfr("24flint24") == "flint" and L.klucze("ab12")["bez_cyfr"] == ""
    assert L.levenshtein("bentley", "bentlee") == 1 and L.levenshtein("kitten", "sitting") == 3
    # G21: dekodowanie slugów (przykłady z prawdziwych par A7) i pierwszy człon
    assert L.dekoduj_slug("re3z_2540l") == "re3z@l" and L.dekoduj_slug("_2540zazzor_2540") == "@zazzor@"
    assert L.dekoduj_slug(SLUG_FLAGA) == "Белый-флаг", L.dekoduj_slug(SLUG_FLAGA)
    assert L.norm_w11(L.dekoduj_slug("quot-vinnu-quot")) == "vinnu"
    # funkcja jest agresywna („Mark_lt” → „Mark_”), dlatego stosowana tylko na FORA_SLUG — sprawdza to konto na f1 niżej
    assert L.dekoduj_slug("Mark_lt") == "Mark_"
    assert L.klucz_pierwszy_czlon("Julius Von") == "julius" and L.klucz_pierwszy_czlon("SIR.BOSS") == ""
    assert L.klucz_pierwszy_czlon("Bentley") == "" and L.klucz_pierwszy_czlon("Грибник") == ""
    # model znakowy: wartości policzone ręcznie (n = 3, jeden klucz „ab”, alfabet {a, b, $} → V = 3)
    m = L.ModelZnakowy(["ab"], n=3)
    assert abs(m.bity("ab", loo=False) - 3.0) < 1e-9            # 3 trigramy, każdy (1+1)/(1+3)
    assert abs(m.bity("ab", loo=True) - 3 * math.log2(3)) < 1e-9  # po wyjęciu „ab”: każdy (0+1)/(0+3)

    with tempfile.TemporaryDirectory() as kat:
        baza, zi, ogr = swiat(kat)
        wyj = os.path.join(kat, "l1.csv")
        rows, pods = L.uruchom(zi, baza, wyj, ograniczenia=ogr)
        par = {(r["nick_ziarna"], r["forum"], r["autor"]): r for r in rows}
        typ = lambda n, f, a: par[(n, f, a)]["typ"] if (n, f, a) in par else None
        # każdy typ klucza
        assert typ("Грибник", "f1", "Gribnik") == "translit"
        assert typ("Bentley", "f3", "Bentley") == "dokladne"
        assert typ("Bentley", "f3", "Ben-tley") == "normalizacja"
        assert typ("Bentley", "f1", "Bеntley") == "homoglif"
        assert typ("Bentley", "f2", "b3ntl3y") == "leet"
        assert typ("Bentley", "f2", "bentlee") == "edycja1" and par[("Bentley", "f2", "bentlee")]["odleglosc"] == 1
        assert typ("flint", "f1", "flint24") == "bez_cyfr"
        # G21: fora ze slugiem — klucze z nicka po dekodowaniu; na f1 te same zapisy nie są dekodowane
        assert typ("Re3z@l", "crackingarena", "re3z_2540l") == "dokladne"
        assert par[("Re3z@l", "crackingarena", "re3z_2540l")]["autor_dekod"] == "re3z@l"
        assert typ("Белый Флаг", "garage4hackers", SLUG_FLAGA) == "normalizacja"
        assert typ("vinnu", "garage4hackers", "quot-vinnu-quot") == "normalizacja"
        assert typ("Julius Von", "crackingarena", "julius") == "slug_uciety"
        assert par[("Julius Von", "crackingarena", "julius")]["ocena"] in ("sredni", "slaby")
        assert typ("Re3z@l", "f1", "re3z_2540l") is None and typ("Julius Von", "f1", "julius") is None
        assert par[("Bentley", "f3", "Bentley")]["autor_dekod"] == ""
        assert float(par[("Julius Von", "crackingarena", "julius")]["zaskoczenie_bity"]) > math.log2(L.W_PERITO)
        # slug_uciety tylko przy rzadkim członie: przy W = 2^100 (próg 100 bitów) nic nie jest rzadkie → para znika,
        # inne typy zostają (decyzja użytkownika 2026-12-09)
        rows2, _ = L.uruchom(zi, baza, os.path.join(kat, "l1b.csv"), ograniczenia=ogr, populacja=2 ** 100)
        k2 = {(r["nick_ziarna"], r["forum"], r["autor"]): r["typ"] for r in rows2}
        assert ("Julius Von", "crackingarena", "julius") not in k2
        assert k2.get(("Re3z@l", "crackingarena", "re3z_2540l")) == "dokladne"
        # brak edycja1 dla krótkich kluczy („abcde” vs „abcdx”, 5 znaków)
        assert not any(r["nick_ziarna"] == "abcde" for r in rows)
        # pospolitość: „green” na trzech forach → 3 konta o kluczu, nie „silny”
        g = [r for r in rows if r["nick_ziarna"] == "Green"]
        assert len(g) == 3 and all(r["autorow_o_kluczu"] == 3 and r["ocena"] == "sredni" for r in g)
        # rzadki, unikalny, długi klucz translit → „silny”
        assert par[("Грибник", "f1", "Gribnik")]["ocena"] == "silny", par[("Грибник", "f1", "Gribnik")]
        # unikalny w korpusie, ale przewidywalny nick („user7” wśród 300 „userN”) — poniżej progu log2 W → nie „silny”
        u = par[("user7", "f4", "user7")]
        assert u["autorow_o_kluczu"] == 1 and float(u["zaskoczenie_bity"]) < math.log2(L.W_PERITO) and u["ocena"] == "sredni"
        # filtr czasu: wszystkie posty Boa w oknie → wykluczony; Partial — 1 z 2 datowanych → flaga, nie wykluczenie
        assert par[("Boa", "f1", "Boa")]["ocena"] == "wykluczony"
        p = par[("Partial", "f2", "Partial")]
        assert p["ocena"] != "wykluczony" and p["w_oknie"] == 1 and p["postow"] == 3 and p["postow_bez_daty"] == 1
        assert p["odsetek_przed_publiczna"] == "0.50" and p["data_min"].startswith("2018-01-01")
        # zaskoczenie: nick w stylu korpusu („userNNN”) mniej zaskakujący niż nietypowy
        model = L.ModelZnakowy(list(L.Indeks([(f, a) for f, a, _ in KONTA]).idx["translit"]))
        assert model.bity("user77") < model.bity("gribnik")
        # wyjście bez treści postów
        naglowek = open(wyj, encoding="utf-8").readline()
        assert "content" not in naglowek and "thread_title" not in naglowek
        assert os.path.exists(os.path.join(kat, "l1_podsumowanie.txt"))
        # regresja: każde dopasowanie W1.1 (prawdziwy skrypt) jest w L1 z tym samym typem
        w11 = os.path.join(kat, "w11.csv")
        subprocess.run([sys.executable, "-I", "-X", "utf8", os.path.join(TU, "w11_dopasuj_ziarna.py"), zi, baza, w11],
                       check=True, capture_output=True)
        stare = list(csv.DictReader(open(w11, encoding="utf-8")))
        assert stare, "W1.1 nic nie dopasował na świecie testowym — test regresji byłby pusty"
        for r in stare:
            k = (r["nick_ziarna"], r["forum"], r["autor"])
            assert k in par and par[k]["typ"] == r["dopasowanie"], (k, r["dopasowanie"], par.get(k, {}).get("typ"))


def mutacje():
    """Każda mutacja musi wywołać błąd testów."""
    wykryte = []
    stary = L.TRANSLIT["г"]
    L.TRANSLIT["г"] = "x"
    try:
        testy()
    except AssertionError:
        wykryte.append("tabela transliteracji")
    finally:
        L.TRANSLIT["г"] = stary
    stary = L.MIN_DL_EDYCJA
    L.MIN_DL_EDYCJA = 5
    try:
        testy()
    except AssertionError:
        wykryte.append("próg długości edycja1")
    finally:
        L.MIN_DL_EDYCJA = stary
    stary = L.FORA_SLUG
    L.FORA_SLUG = stary | {"f1"}  # dekodowanie i ucięcie także na forum bez slugów
    try:
        testy()
    except AssertionError:
        wykryte.append("zakres forów ze slugiem")
    finally:
        L.FORA_SLUG = stary
    stary = L._SLUG_PCT
    L._SLUG_PCT = re.compile(r"(?!x)x")  # dekodowanie %XX wyłączone
    try:
        testy()
    except AssertionError:
        wykryte.append("dekodowanie %XX")
    finally:
        L._SLUG_PCT = stary
    assert wykryte == ["tabela transliteracji", "próg długości edycja1", "zakres forów ze slugiem", "dekodowanie %XX"], \
        f"mutacje niewykryte: {wykryte}"
    return wykryte


if __name__ == "__main__":
    testy()
    print("testy: OK")
    print("mutacje wykryte:", ", ".join(mutacje()))
    testy()  # po przywróceniu modułu znów przechodzą
    print("WSZYSTKO OK")
