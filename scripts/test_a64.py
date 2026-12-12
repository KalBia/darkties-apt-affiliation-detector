"""Test a64_search_contacts.py on synthetic dumps (no real data).

Usage:
    python -I -X utf8 scripts/test_a64.py

Checks: ICQ with separators and the context flag, no hit inside a longer number, Jabber with [at]/[dot], no hit after
a letter before the identifier or with a longer domain, an e-mail as an HTML entity only in the HTML column, a full
stop at the end of a sentence, a signature in a CSV dump, dates from the database (and a missing date), the CLI with
two contact files. Mutations (plain "@" only, ICQ without digit boundaries) must be detected.
"""
import csv, os, re, shutil, sqlite3, subprocess, sys, tempfile, zipfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import a64_search_contacts as A  # noqa: E402

SQL = ("CREATE TABLE `aposts` (\n  `postID` int(11) NOT NULL,\n  `threadID` int(11),\n  `authorName` varchar(64),\n"
       "  `flatContent` text,\n  `contentWithHTMLTag` text\n);\n"
       "INSERT INTO `aposts` VALUES "
       "(1,10,'alfa','пиши в асю 463-33-55','x'),"
       "(2,10,'beta','цена 14633355 руб','x'),"
       "(3,11,'gamma','contact chopin [at] exploit [dot] im','x'),"
       "(4,11,'delta','xchopin@exploit.im','x'),"
       "(5,12,'eps','mail: artem-korp','<b>mail: artem-korp&#64;mail.ru</b>'),"
       "(6,12,'zeta','4633355','x'),"
       "(7,13,'eta','write: artem-korp@mail.ru.','x'),"
       "(8,13,'theta','artem-korp@mail.rux','x');\n")
CSV_B = ("postID,threadID,authorName,flatContent,signature\r\n"
         "1,5,iota,ordinary post,jabber: GrandMaster@verified.pm\r\n")
CONTACTS_1 = ("actor_id,type,identifier,source\r\n"
              "danabot_onix,icq,4633355,p22\r\n"
              "danabot_onix,email,artem-korp@mail.ru,p22\r\n"
              "danabot_chopin,jabber,chopin@exploit.im,p29\r\n")
CONTACTS_2 = ("ent_num,actor_id,matched_aliases,type,identifier,source\r\n"
              "1,danabot_onix,x,jabber,grandmaster@verified.pm,OFAC\r\n")

EXPECTED = {("alfa", "4633355", "flatcontent", 1), ("zeta", "4633355", "flatcontent", 0),
            ("gamma", "chopin@exploit.im", "flatcontent", ""), ("eps", "artem-korp@mail.ru", "contentwithhtmltag", ""),
            ("eta", "artem-korp@mail.ru", "flatcontent", ""), ("iota", "grandmaster@verified.pm", "signature", "")}


def build(tmp):
    for forum, files in {"A": {"APosts.sql": SQL}, "B": {"BPosts.csv": CSV_B}}.items():
        d = os.path.join(tmp, "raw", forum)
        os.makedirs(d)
        with zipfile.ZipFile(os.path.join(d, forum + ".zip"), "w") as z:
            for n, t in files.items():
                z.writestr(n, t)
    for n, t in {"k1.csv": CONTACTS_1, "k2.csv": CONTACTS_2}.items():
        with open(os.path.join(tmp, n), "w", encoding="utf-8", newline="") as f:
            f.write(t)
    con = sqlite3.connect(os.path.join(tmp, "db.sqlite"))
    con.execute("CREATE TABLE posts (forum, post_id, author)")
    con.execute("CREATE TABLE dates (rid, date_iso)")
    con.execute("INSERT INTO posts VALUES ('a', 1, 'alfa')")
    con.execute("INSERT INTO dates VALUES (1, '2010-05-01T12:00:00')")
    con.commit()
    con.close()


def as_set(hits):
    return {(t["author"], t["identifier"], t["fields"], t["icq_context"]) for t in hits}


def check(tmp):
    k = A.read_contacts([os.path.join(tmp, "k1.csv"), os.path.join(tmp, "k2.csv")])
    hits = A.search(tmp, k)
    return [] if as_set(hits) == EXPECTED else [f"hits {sorted(as_set(hits), key=str)} != {sorted(EXPECTED, key=str)}"]


def main():
    tmp = tempfile.mkdtemp()
    errors = []
    try:
        build(tmp)
        errors += check(tmp)
        # CLI path with the database: dates
        out = os.path.join(tmp, "out.csv")
        p = subprocess.run([sys.executable, "-I", "-X", "utf8", os.path.join(os.path.dirname(os.path.abspath(__file__)),
                            "a64_search_contacts.py"), "--azsecure", tmp, "--db", os.path.join(tmp, "db.sqlite"),
                            "--contacts", os.path.join(tmp, "k1.csv"), os.path.join(tmp, "k2.csv"), "--out", out],
                           capture_output=True, text=True, encoding="utf-8")
        if p.returncode != 0:
            errors.append(f"CLI exit {p.returncode}: {p.stderr[-300:]}")
        else:
            with open(out, encoding="utf-8") as f:
                rows = list(csv.DictReader(f))
            dates = {r["author"]: r["date"] for r in rows}
            if len(rows) != len(EXPECTED) or dates.get("alfa") != "2010-05-01T12:00:00" or dates.get("zeta") != "":
                errors.append(f"CLI: rows {len(rows)}, dates {dates}")
        # wrong identifier type -> error
        bad = os.path.join(tmp, "bad.csv")
        with open(bad, "w", encoding="utf-8") as f:
            f.write("actor_id,type,identifier,source\nx,skype,abc,y\n")
        try:
            A.read_contacts([bad])
            errors.append("unknown type did not raise an error")
        except SystemExit:
            pass
        # mutation 1: plain "@" only
        orig_at = A.AT
        A.AT = r"@"
        try:
            if not check(tmp):
                errors.append("mutation (plain @) NOT detected")
        finally:
            A.AT = orig_at
        # mutation 2: ICQ without digit boundaries
        orig_p = A.pattern
        A.pattern = lambda kind, ident: re.compile(r"[-\s]?".join(re.sub(r"\D", "", ident))) if kind == "icq" else orig_p(kind, ident)
        try:
            if not check(tmp):
                errors.append("mutation (ICQ without boundaries) NOT detected")
        finally:
            A.pattern = orig_p
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    for e in errors:
        print("ERROR:", e)
    print("ALL OK" if not errors else f"ERRORS: {len(errors)}")
    sys.exit(1 if errors else 0)


if __name__ == "__main__":
    main()
