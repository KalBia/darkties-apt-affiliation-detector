"""Test a64_szukaj_kontaktow.py na syntetycznych zrzutach (bez prawdziwych danych).

Użycie:
    python -I -X utf8 scripts/test_a64.py

Sprawdza: ICQ z separatorami i flagą kontekstu, brak trafienia w dłuższej liczbie, Jabber z [at]/[dot], brak trafienia
po literze przed identyfikatorem i przy dłuższej domenie, e-mail jako encja HTML tylko w kolumnie HTML, kropka na końcu
zdania, podpis w zrzucie CSV, daty z bazy (i brak daty), CLI z dwoma plikami kontaktów. Mutacje (samo „@”, ICQ bez granicy
cyfr) muszą zostać wykryte.
"""
import csv, os, re, shutil, sqlite3, subprocess, sys, tempfile, zipfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import a64_szukaj_kontaktow as A  # noqa: E402

SQL = ("CREATE TABLE `aposts` (\n  `postID` int(11) NOT NULL,\n  `threadID` int(11),\n  `authorName` varchar(64),\n"
       "  `flatContent` text,\n  `contentWithHTMLTag` text\n);\n"
       "INSERT INTO `aposts` VALUES "
       "(1,10,'alfa','пиши в асю 463-33-55','x'),"
       "(2,10,'beta','цена 14633355 руб','x'),"
       "(3,11,'gamma','contact chopin [at] exploit [dot] im','x'),"
       "(4,11,'delta','xchopin@exploit.im','x'),"
       "(5,12,'eps','mail: artem-korp','<b>mail: artem-korp&#64;mail.ru</b>'),"
       "(6,12,'zeta','4633355','x'),"
       "(7,13,'eta','pisz: artem-korp@mail.ru.','x'),"
       "(8,13,'theta','artem-korp@mail.rux','x');\n")
CSV_B = ("postID,threadID,authorName,flatContent,signature\r\n"
         "1,5,iota,zwykly post,jabber: GrandMaster@verified.pm\r\n")
KONTAKTY_1 = ("aktor_id,typ,identyfikator,zrodlo\r\n"
              "danabot_onix,icq,4633355,s22\r\n"
              "danabot_onix,email,artem-korp@mail.ru,s22\r\n"
              "danabot_chopin,jabber,chopin@exploit.im,s29\r\n")
KONTAKTY_2 = "ent_num,aktor_id,aliasy_dopasowane,typ,identyfikator,zrodlo\r\n1,danabot_onix,x,jabber,grandmaster@verified.pm,OFAC\r\n"

OCZEK = {("alfa", "4633355", "flatcontent", 1), ("zeta", "4633355", "flatcontent", 0),
         ("gamma", "chopin@exploit.im", "flatcontent", ""), ("eps", "artem-korp@mail.ru", "contentwithhtmltag", ""),
         ("eta", "artem-korp@mail.ru", "flatcontent", ""), ("iota", "grandmaster@verified.pm", "signature", "")}


def zbuduj(tmp):
    for forum, pliki in {"A": {"APosts.sql": SQL}, "B": {"BPosts.csv": CSV_B}}.items():
        d = os.path.join(tmp, "surowe", forum)
        os.makedirs(d)
        with zipfile.ZipFile(os.path.join(d, forum + ".zip"), "w") as z:
            for n, t in pliki.items():
                z.writestr(n, t)
    for n, t in {"k1.csv": KONTAKTY_1, "k2.csv": KONTAKTY_2}.items():
        with open(os.path.join(tmp, n), "w", encoding="utf-8", newline="") as f:
            f.write(t)
    con = sqlite3.connect(os.path.join(tmp, "baza.sqlite"))
    con.execute("CREATE TABLE posty (forum, post_id, author)")
    con.execute("CREATE TABLE daty (rid, data_iso)")
    con.execute("INSERT INTO posty VALUES ('a', 1, 'alfa')")
    con.execute("INSERT INTO daty VALUES (1, '2010-05-01T12:00:00')")
    con.commit()
    con.close()


def zbior(tr):
    return {(t["autor"], t["identyfikator"], t["pola"], t["kontekst_icq"]) for t in tr}


def sprawdz(tmp):
    k = A.wczytaj_kontakty([os.path.join(tmp, "k1.csv"), os.path.join(tmp, "k2.csv")])
    tr = A.szukaj(tmp, k)
    return [] if zbior(tr) == OCZEK else [f"trafienia {sorted(zbior(tr), key=str)} != {sorted(OCZEK, key=str)}"]


def main():
    tmp = tempfile.mkdtemp()
    bledy = []
    try:
        zbuduj(tmp)
        bledy += sprawdz(tmp)
        # ścieżka CLI z bazą: daty
        wyj = os.path.join(tmp, "wyj.csv")
        p = subprocess.run([sys.executable, "-I", "-X", "utf8", os.path.join(os.path.dirname(os.path.abspath(__file__)),
                            "a64_szukaj_kontaktow.py"), "--azsecure", tmp, "--baza", os.path.join(tmp, "baza.sqlite"),
                            "--kontakty", os.path.join(tmp, "k1.csv"), os.path.join(tmp, "k2.csv"), "--wyj", wyj],
                           capture_output=True, text=True, encoding="utf-8")
        if p.returncode != 0:
            bledy.append(f"CLI kod {p.returncode}: {p.stderr[-300:]}")
        else:
            with open(wyj, encoding="utf-8") as f:
                w = list(csv.DictReader(f))
            daty = {r["autor"]: r["data"] for r in w}
            if len(w) != len(OCZEK) or daty.get("alfa") != "2010-05-01T12:00:00" or daty.get("zeta") != "":
                bledy.append(f"CLI: wierszy {len(w)}, daty {daty}")
        # zły typ identyfikatora -> błąd
        zly = os.path.join(tmp, "zly.csv")
        with open(zly, "w", encoding="utf-8") as f:
            f.write("aktor_id,typ,identyfikator,zrodlo\nx,skype,abc,y\n")
        try:
            A.wczytaj_kontakty([zly])
            bledy.append("nieznany typ nie wywołał błędu")
        except SystemExit:
            pass
        # mutacja 1: tylko zwykłe „@”
        oryg_at = A.AT
        A.AT = r"@"
        try:
            if not sprawdz(tmp):
                bledy.append("mutacja (samo @) NIE wykryta")
        finally:
            A.AT = oryg_at
        # mutacja 2: ICQ bez granicy cyfr
        oryg_w = A.wzorzec
        A.wzorzec = lambda typ, ident: re.compile(r"[-\s]?".join(re.sub(r"\D", "", ident))) if typ == "icq" else oryg_w(typ, ident)
        try:
            if not sprawdz(tmp):
                bledy.append("mutacja (ICQ bez granic) NIE wykryta")
        finally:
            A.wzorzec = oryg_w
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    for b in bledy:
        print("BŁĄD:", b)
    print("WSZYSTKO OK" if not bledy else f"BŁĘDÓW: {len(bledy)}")
    sys.exit(1 if bledy else 0)


if __name__ == "__main__":
    main()
