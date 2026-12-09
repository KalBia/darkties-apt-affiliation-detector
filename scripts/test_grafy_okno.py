"""Testy grafy_okno.py. Uruchomienie:
    python -I -X utf8 scripts/test_grafy_okno.py                # świat syntetyczny + mutacje
    python -I -X utf8 scripts/test_grafy_okno.py --dane dane/azsecure   # + regresja na danych: bez okna pliki
                                                                  #   identyczne z grafy/ (w12_graf.py, a7_cytaty.py)
Wypisuje WSZYSTKO OK albo przerywa na pierwszym błędzie (zasada B2: mutacje muszą zostać wykryte).
"""
import csv, filecmp, os, sqlite3, subprocess, sys, tempfile

TU = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, TU)
import grafy_okno as G  # noqa: E402

# (forum, post_id, thread_id, autor, post_seq, data)
POSTY = [("f1", 1, "t1", "ala", 1, "2014-05-01"),   # wątek t1 założony przed oknem 2015
         ("f1", 2, "t1", "bob", 2, "2015-01-10"),   # odpowiedź w oknie → bob -> ala
         ("f1", 3, "t1", "cyd", 3, "2016-03-01"),   # po oknie
         ("f1", 4, "t1", "dan", 4, None),           # bez daty — przy oknie pomijany
         ("f1", 5, "t2", "bob", 1, "2015-02-01"),
         ("f1", 6, "t2", "ala", 2, "2015-12-31"),   # granica „do 2015” włącznie → ala -> bob
         ("f1", 7, "t2", "bob", 3, "2015-06-01"),   # pętla własna — pomijana
         ("f1", 8, "t2", "", 4, "2015-06-02"),      # bez autora — pomijany
         ("exetools", 1, None, "x", 1, "2015-01-01"), ("exetools", 2, None, "y", 2, "2015-01-02")]
# cytaty: (forum, post_id cytującego, autor, cytowany, metoda)
CYTATY = [("f1", 6, "ala", "bob", "post_id"), ("f1", 3, "cyd", "ala", "nick_watek"), ("f1", 2, "bob", "ala", "nick_forum"),
          ("f1", 4, "dan", "ala", "post_id"), ("exetools", 2, "y", "x", "post_id")]


def swiat(kat):
    baza = os.path.join(kat, "t.sqlite")
    con = sqlite3.connect(baza)
    con.execute("CREATE TABLE posty (forum, post_id, thread_id, author, post_seq)")
    con.execute("CREATE TABLE daty (rid INTEGER PRIMARY KEY, data_iso TEXT)")
    for forum, pid, tid, au, seq, d in POSTY:
        cur = con.execute("INSERT INTO posty VALUES (?,?,?,?,?)", (forum, pid, tid, au, seq))
        con.execute("INSERT INTO daty VALUES (?,?)", (cur.lastrowid, d + "T00:00:00" if d else None))
    con.commit()
    con.close()
    cyt = os.path.join(kat, "c.csv")
    with open(cyt, "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(["forum", "post_id", "thread_id", "autor", "cytowany", "cytowany_post_id", "nick_w_cytacie", "regula",
                    "kontener", "metoda", "zgodnosc_nicka", "ten_sam_watek"])
        for forum, pid, au, cy, m in CYTATY:
            w.writerow([forum, pid, "", au, cy, "", "", "", "", m, "", ""])
    return baza, cyt


def kraw(kat, forum, war):
    p = os.path.join(kat, f"{forum}_eve_{war}.csv")
    return {(r["zrodlo"], r["cel"]): int(r["waga"]) for r in csv.DictReader(open(p, encoding="utf-8"))} \
        if os.path.exists(p) else None


def testy():
    assert G.w_oknie("2015-12-31T23:59:00", "2015", "2015") and not G.w_oknie("2016-01-01T00:00:00", None, "2015")
    assert G.w_oknie(None, None, None) and not G.w_oknie(None, "2015", None)
    with tempfile.TemporaryDirectory() as kat:
        baza, cyt = swiat(kat)
        pelny, okno = os.path.join(kat, "pelny"), os.path.join(kat, "okno")
        G.uruchom(baza, cyt, pelny)
        G.uruchom(baza, cyt, okno, od="2015", do="2015")
        # bez okna: wszystkie odpowiedzi
        assert kraw(pelny, "f1", "b") == {("bob", "ala"): 1, ("cyd", "ala"): 1, ("dan", "ala"): 1, ("ala", "bob"): 1}
        # okno 2015: autor t1 z historii sprzed okna (ala), cyd po oknie, dan bez daty, granica włącznie
        assert kraw(okno, "f1", "b") == {("bob", "ala"): 1, ("ala", "bob"): 1}, kraw(okno, "f1", "b")
        # cytaty: nick_forum poza grafem; w oknie tylko post 6 (post 3 — 2016, post 4 — bez daty)
        assert kraw(pelny, "f1", "a") == {("ala", "bob"): 1, ("cyd", "ala"): 1, ("dan", "ala"): 1}
        assert kraw(okno, "f1", "a") == {("ala", "bob"): 1}
        assert kraw(okno, "f1", "ab") == {("bob", "ala"): 1, ("ala", "bob"): 2}
        # forum bez thread_id: brak (b), (ab) = (a)
        assert kraw(okno, "exetools", "b") is None and kraw(okno, "exetools", "ab") == {("y", "x"): 1}
        rap = open(os.path.join(okno, "raport.txt"), encoding="utf-8").read()
        assert "bez daty 1" in rap and "od 2015 do 2015" in rap
        # regresja: (b) bez okna bajt w bajt jak prawdziwy w12_graf.py na tej samej bazie
        w12 = os.path.join(kat, "w12")
        subprocess.run([sys.executable, "-I", "-X", "utf8", os.path.join(TU, "w12_graf.py"), baza, w12,
                        os.path.join(kat, "w12.txt")], check=True, capture_output=True)
        assert filecmp.cmp(os.path.join(w12, "f1_eve_b.csv"), os.path.join(pelny, "f1_eve_b.csv"), shallow=False)
        # błędna data → kod 2
        r = subprocess.run([sys.executable, "-I", "-X", "utf8", os.path.join(TU, "grafy_okno.py"), "--baza", baza,
                            "--cytaty", cyt, "--kat", okno, "--od", "15"], capture_output=True)
        assert r.returncode == 2


def regresja_dane(cel):
    """Bez okna pliki identyczne z grafami pełnymi z w12_graf.py i a7_cytaty.py."""
    kat_pelne = os.path.join(cel, "grafy")
    with tempfile.TemporaryDirectory() as kat:
        G.uruchom(os.path.join(cel, "azsecure.sqlite"), os.path.join(cel, "a7_cytaty.csv"), kat)
        pliki = sorted(n for n in os.listdir(kat) if n.endswith(".csv"))
        assert pliki == sorted(n for n in os.listdir(kat_pelne) if n.endswith(".csv")), "inny zestaw plików"
        rozne = [n for n in pliki if not filecmp.cmp(os.path.join(kat, n), os.path.join(kat_pelne, n), shallow=False)]
        assert not rozne, f"różne od grafów pełnych: {rozne}"
        return len(pliki)


def mutacje():
    wykryte = []
    stary = G.w_oknie
    G.w_oknie = lambda d, od, do: True  # okno ignorowane
    try:
        testy()
    except AssertionError:
        wykryte.append("okno ignorowane")
    finally:
        G.w_oknie = stary
    stary = G.KRAWEDZ_A
    G.KRAWEDZ_A = ("post_id", "nick_watek", "nick_forum")  # cytaty spoza grafu głównego
    try:
        testy()
    except AssertionError:
        wykryte.append("metody cytatów")
    finally:
        G.KRAWEDZ_A = stary
    assert wykryte == ["okno ignorowane", "metody cytatów"], f"mutacje niewykryte: {wykryte}"
    return wykryte


if __name__ == "__main__":
    testy()
    print("testy: OK")
    print("mutacje wykryte:", ", ".join(mutacje()))
    testy()
    if "--dane" in sys.argv:
        print(f"regresja na danych: {regresja_dane(sys.argv[sys.argv.index('--dane') + 1])} plików identycznych")
    print("WSZYSTKO OK")
