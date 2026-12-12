"""Test azsecure_contacts.py on synthetic archives (no real data).

Usage:
    python -I -X utf8 scripts/test_contacts.py

Test world:
- forum A: the same dataset as APosts.csv and APosts.sql (different ICQ values) - the CSV must win, as in the
  converter; the CSV has authorICQ and authorEmail; empty values and "0" are dropped;
- forum B: only BPosts.sql with authorICQ;
- forum C: only CPosts.csv without contact fields (skipped, but reported).
Mutation: the old member selection (only .sql, as in azsecure_icq.py) must be detected.
"""
import os, shutil, sys, tempfile, zipfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import azsecure_contacts as K  # noqa: E402

CSV_A = ("postID,authorName,authorICQ,authorEmail,flatContent\r\n"
         "1,alfa,111,alfa@example.org,text with icq 999\r\n"
         "2,alfa,111,,text\r\n"
         "3,beta,0,,text\r\n"
         "4,gamma,,g@example.org,text\r\n")
SQL_A = ("CREATE TABLE `aposts` (\n  `postID` int(11) NOT NULL,\n  `authorName` varchar(64),\n"
         "  `authorICQ` varchar(32),\n  `flatContent` text\n);\n"
         "INSERT INTO `aposts` VALUES (1,'alfa','777','t'),(2,'beta','888','t');\n")
SQL_B = ("CREATE TABLE `bposts` (\n  `postID` int(11) NOT NULL,\n  `authorName` varchar(64),\n"
         "  `authorICQ` int(11),\n  `flatContent` text\n);\n"
         "INSERT INTO `bposts` VALUES (1,'delta',12345,'t'),(2,'delta',12345,'t'),(3,'eps',NULL,'t');\n")
CSV_C = "postID,authorName,flatContent\r\n1,zeta,text\r\n"


def build(folder):
    for forum, files in {"A": {"APosts.csv": CSV_A, "APosts.sql": SQL_A}, "B": {"BPosts.sql": SQL_B},
                         "C": {"CPosts.csv": CSV_C}}.items():
        d = os.path.join(folder, "raw", forum)
        os.makedirs(d)
        with zipfile.ZipFile(os.path.join(d, forum + ".zip"), "w") as z:
            for n, t in files.items():
                z.writestr(n, t)


def check(folder):
    counts, report = K.process(folder)
    expected = {("a", "alfa", "authoricq", "111"): 2, ("a", "alfa", "authoremail", "alfa@example.org"): 1,
                ("a", "gamma", "authoremail", "g@example.org"): 1, ("b", "delta", "authoricq", "12345"): 2}
    errors = []
    if dict(counts) != expected:
        errors.append(f"counts {dict(counts)} != {expected}")
    forums = {(e["forum"], e["format"]) for e in report}
    if forums != {("a", "csv"), ("b", "sql"), ("c", "csv")}:
        errors.append(f"members {forums}")
    c = next((e for e in report if e["forum"] == "c"), None)
    if not c or c["contact"] or c["rows"] != 0:
        errors.append("forum C: should have no contact columns and be stopped early")
    if K.contact_columns(["flatcontent", "authoricq", "authormembership", "postauthorjoindate", "authoremail"]) \
            != ["authoricq", "authoremail"]:
        errors.append("contact column recognition")
    return errors


def main():
    tmp = tempfile.mkdtemp()
    try:
        build(tmp)
        errors = check(tmp)
        # mutation: member selection as in the old azsecure_icq.py (only .sql)
        orig = K.archive_members
        K.archive_members = lambda zf: [m for m in zf.infolist() if m.filename.lower().endswith(".sql")]
        try:
            if not check(tmp):
                errors.append("mutation (only .sql) NOT detected")
        finally:
            K.archive_members = orig
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    for e in errors:
        print("ERROR:", e)
    print("ALL OK" if not errors else f"ERRORS: {len(errors)}")
    sys.exit(1 if errors else 0)


if __name__ == "__main__":
    main()
