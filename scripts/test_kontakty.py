"""Test azsecure_kontakty.py na syntetycznych archiwach (bez prawdziwych danych).

Użycie:
    python -I -X utf8 scripts/test_kontakty.py

Świat testowy:
- forum A: ten sam zbiór jako APosts.csv i APosts.sql (różne wartości ICQ) — ma wygrać CSV, jak w konwerterze;
  CSV ma kolumny authorICQ i authorEmail; puste i „0” odrzucane;
- forum B: tylko BPosts.sql z authorICQ;
- forum C: tylko CPosts.csv bez pól kontaktowych (pomijany, ale raportowany).
Mutacja: stary wybór członków (tylko .sql, jak azsecure_icq.py) musi zostać wykryty.
"""
import io, os, shutil, sys, tempfile, zipfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import azsecure_kontakty as K  # noqa: E402

CSV_A = ("postID,authorName,authorICQ,authorEmail,flatContent\r\n"
         "1,alfa,111,alfa@example.org,tekst z icq 999\r\n"
         "2,alfa,111,,tekst\r\n"
         "3,beta,0,,tekst\r\n"
         "4,gamma,,g@example.org,tekst\r\n")
SQL_A = ("CREATE TABLE `aposts` (\n  `postID` int(11) NOT NULL,\n  `authorName` varchar(64),\n"
         "  `authorICQ` varchar(32),\n  `flatContent` text\n);\n"
         "INSERT INTO `aposts` VALUES (1,'alfa','777','t'),(2,'beta','888','t');\n")
SQL_B = ("CREATE TABLE `bposts` (\n  `postID` int(11) NOT NULL,\n  `authorName` varchar(64),\n"
         "  `authorICQ` int(11),\n  `flatContent` text\n);\n"
         "INSERT INTO `bposts` VALUES (1,'delta',12345,'t'),(2,'delta',12345,'t'),(3,'eps',NULL,'t');\n")
CSV_C = "postID,authorName,flatContent\r\n1,zeta,tekst\r\n"


def zbuduj(katalog):
    for forum, pliki in {"A": {"APosts.csv": CSV_A, "APosts.sql": SQL_A}, "B": {"BPosts.sql": SQL_B},
                         "C": {"CPosts.csv": CSV_C}}.items():
        d = os.path.join(katalog, "surowe", forum)
        os.makedirs(d)
        with zipfile.ZipFile(os.path.join(d, forum + ".zip"), "w") as z:
            for n, t in pliki.items():
                z.writestr(n, t)


def sprawdz(katalog):
    licz, raport = K.przetworz(katalog)
    oczek = {("a", "alfa", "authoricq", "111"): 2, ("a", "alfa", "authoremail", "alfa@example.org"): 1,
             ("a", "gamma", "authoremail", "g@example.org"): 1, ("b", "delta", "authoricq", "12345"): 2}
    bledy = []
    if dict(licz) != oczek:
        bledy.append(f"liczniki {dict(licz)} != {oczek}")
    fora = {(w["forum"], w["format"]) for w in raport}
    if fora != {("a", "csv"), ("b", "sql"), ("c", "csv")}:
        bledy.append(f"członkowie {fora}")
    c = next((w for w in raport if w["forum"] == "c"), None)
    if not c or c["kontaktowe"] or c["wierszy"] != 0:
        bledy.append("forum C: powinno być bez kolumn kontaktowych i przerwane")
    if K.kolumny_kontaktowe(["flatcontent", "authoricq", "authormembership", "postauthorjoindate", "authoremail"]) \
            != ["authoricq", "authoremail"]:
        bledy.append("rozpoznawanie kolumn kontaktowych")
    return bledy


def main():
    tmp = tempfile.mkdtemp()
    try:
        zbuduj(tmp)
        bledy = sprawdz(tmp)
        # mutacja: wybór członków jak w starym azsecure_icq.py (tylko .sql)
        oryg = K.czlonkowie
        K.czlonkowie = lambda zf: [m for m in zf.infolist() if m.filename.lower().endswith(".sql")]
        try:
            if not sprawdz(tmp):
                bledy.append("mutacja (tylko .sql) NIE została wykryta")
        finally:
            K.czlonkowie = oryg
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    for b in bledy:
        print("BŁĄD:", b)
    print("WSZYSTKO OK" if not bledy else f"BŁĘDÓW: {len(bledy)}")
    sys.exit(1 if bledy else 0)


if __name__ == "__main__":
    main()
