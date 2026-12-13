"""Test darkties.labels.contact_search on synthetic dumps (no real data).

Usage:
    uv run pytest tests/test_contact_search.py

Checks: ICQ with separators and the context flag, no hit inside a longer number, Jabber with [at]/[dot], no hit after
a letter before the identifier or with a longer domain, an e-mail as an HTML entity only in the HTML column, a full
stop at the end of a sentence, a signature in a CSV dump, dates from the database (and a missing date), the CLI with
two contact files. Mutations (plain "@" only, ICQ without digit boundaries) must be detected.
"""

import csv
import os
import re
import sqlite3
import subprocess
import sys
import zipfile

import pytest

from darkties.labels import contact_search as A

SQL = (
    "CREATE TABLE `aposts` (\n  `postID` int(11) NOT NULL,\n  `threadID` int(11),\n  `authorName` varchar(64),\n"
    "  `flatContent` text,\n  `contentWithHTMLTag` text\n);\n"
    "INSERT INTO `aposts` VALUES "
    "(1,10,'alfa','пиши в асю 463-33-55','x'),"
    "(2,10,'beta','цена 14633355 руб','x'),"
    "(3,11,'gamma','contact chopin [at] exploit [dot] im','x'),"
    "(4,11,'delta','xchopin@exploit.im','x'),"
    "(5,12,'eps','mail: artem-korp','<b>mail: artem-korp&#64;mail.ru</b>'),"
    "(6,12,'zeta','4633355','x'),"
    "(7,13,'eta','write: artem-korp@mail.ru.','x'),"
    "(8,13,'theta','artem-korp@mail.rux','x');\n"
)
CSV_B = "postID,threadID,authorName,flatContent,signature\r\n1,5,iota,ordinary post,jabber: GrandMaster@verified.pm\r\n"
CONTACTS_1 = (
    "actor_id,type,identifier,source\r\n"
    "danabot_onix,icq,4633355,p22\r\n"
    "danabot_onix,email,artem-korp@mail.ru,p22\r\n"
    "danabot_chopin,jabber,chopin@exploit.im,p29\r\n"
)
CONTACTS_2 = (
    "ent_num,actor_id,matched_aliases,type,identifier,source\r\n"
    "1,danabot_onix,x,jabber,grandmaster@verified.pm,OFAC\r\n"
)

EXPECTED = {
    ("alfa", "4633355", "flatcontent", 1),
    ("zeta", "4633355", "flatcontent", 0),
    ("gamma", "chopin@exploit.im", "flatcontent", ""),
    ("eps", "artem-korp@mail.ru", "contentwithhtmltag", ""),
    ("eta", "artem-korp@mail.ru", "flatcontent", ""),
    ("iota", "grandmaster@verified.pm", "signature", ""),
}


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


@pytest.fixture
def world(tmp_path):
    build(str(tmp_path))
    return str(tmp_path)


def test_search(world):
    assert check(world) == []


def test_cli_with_dates(world):
    """CLI path with the database: dates from the `dates` table, empty when the post is not in the database."""
    out = os.path.join(world, "out.csv")
    p = subprocess.run(
        [
            sys.executable,
            "-I",
            "-X",
            "utf8",
            "-m",
            "darkties.labels.contact_search",
            "--azsecure",
            world,
            "--db",
            os.path.join(world, "db.sqlite"),
            "--contacts",
            os.path.join(world, "k1.csv"),
            os.path.join(world, "k2.csv"),
            "--out",
            out,
        ],
        capture_output=True,
        text=True,
        encoding="utf-8",
    )
    assert p.returncode == 0, p.stderr[-300:]
    with open(out, encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    dates = {r["author"]: r["date"] for r in rows}
    assert len(rows) == len(EXPECTED) and dates.get("alfa") == "2010-05-01T12:00:00" and dates.get("zeta") == "", (
        len(rows),
        dates,
    )


def test_unknown_identifier_type(tmp_path):
    bad = tmp_path / "bad.csv"
    bad.write_text("actor_id,type,identifier,source\nx,skype,abc,y\n", encoding="utf-8")
    with pytest.raises(SystemExit):
        A.read_contacts([str(bad)])


PATTERN = A.pattern
MUTATIONS = {
    "plain @ only": lambda mp: mp.setattr(A, "AT", r"@"),
    "ICQ without digit boundaries": lambda mp: mp.setattr(
        A,
        "pattern",
        lambda kind, ident: (
            re.compile(r"[-\s]?".join(re.sub(r"\D", "", ident))) if kind == "icq" else PATTERN(kind, ident)
        ),
    ),
}


@pytest.mark.parametrize("mutation", list(MUTATIONS))
def test_mutation_detected(world, monkeypatch, mutation):
    """Every mutation must change the hits (a test must be able to fail); monkeypatch restores the module."""
    MUTATIONS[mutation](monkeypatch)
    assert check(world) != []
