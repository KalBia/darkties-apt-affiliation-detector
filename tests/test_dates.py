"""Tests of darkties.corpus.dates (normalisation of AZSecure post dates) on synthetic raw strings and a tiny
database. Run:
    uv run pytest tests/test_dates.py

Checks: every absolute format (ISO, DD.MM.YYYY, EN/RU month names, vBulletin MM-DD-YYYY with am/pm, HTML tails),
the relative dates and the weekday (anchored at the latest absolute date of the forum), main() building the
`dates` table (ISO, precision, relative flag; a forum without absolute dates keeps its relative rows undated), and
the NN-NN-YYYY order check in the output. Mutation tests deliberately break the module and check that the checks
detect it (a test must be able to fail).
"""

import datetime as dt
import os
import sqlite3
import subprocess
import sys
import tempfile

import pytest

from darkties.corpus import dates as D

POSTS = [
    ("f1", 1, "t1", "ala", "2015-06-10 10:00:00"),
    ("f1", 2, "t1", "bob", "2015-06-12 08:00:00"),  # latest absolute date of f1 (a Friday) = the anchor
    ("f1", 3, "t1", "cyd", "yesterday, 09:30"),  # -> 2015-06-11T09:30:00
    ("f1", 4, "t1", "dan", "сегодня в 10:00"),  # -> 2015-06-12T10:00:00
    ("f1", 5, "t1", "eve", "пятница в 12:00"),  # Friday = the anchor day -> 2015-06-12T12:00:00
    ("f1", 6, "t1", "fox", "???"),  # unparsable
    ("f2", 7, "t2", "gus", "вчера"),  # f2 has no absolute date -> the relative row stays undated
    ("f3", 8, "t3", "hal", "12-31-2014, 3:04 pm"),  # vBulletin MM-DD-YYYY
]


def check_dates():
    errors = []
    if D.parse("2014-05-01 13:04:05") != (dt.datetime(2014, 5, 1, 13, 4, 5), "second", None, None):
        errors.append(f"ISO: {D.parse('2014-05-01 13:04:05')}")
    if D.parse("01.02.2014")[0] != dt.datetime(2014, 2, 1) or D.parse("01.02.2014")[1] != "day":
        errors.append("DD.MM.YYYY day")
    if D.parse("01.02.2014, 15:04")[:2] != (dt.datetime(2014, 2, 1, 15, 4), "minute"):
        errors.append("DD.MM.YYYY minute")
    if D.parse("5 jan 2014")[0] != dt.datetime(2014, 1, 5):
        errors.append("EN month")
    if D.parse("5 янв. 2014")[0] != dt.datetime(2014, 1, 5):
        errors.append("RU short month")
    if D.parse("декабря 25, 2014, 10:30:00 pm")[0] != dt.datetime(2014, 12, 25, 22, 30):
        errors.append("RU genitive")
    if D.parse("Dec 25th, 2014, at 10:30 pm")[0] != dt.datetime(2014, 12, 25, 22, 30):
        errors.append("EN ordinal")
    d, prec, _, md = D.parse("12-31-2014, 3:04 pm")
    if d != dt.datetime(2014, 12, 31, 15, 4) or prec != "minute" or md != ("12", "31"):
        errors.append(f"vBulletin MM-DD: {(d, prec, md)}")
    if D.parse("01-15-2014, 12:00 pm")[0].hour != 12 or D.parse("01-15-2014, 12:00 am")[0].hour != 0:
        errors.append("12 am/pm")
    if D.parse("2014-05-01 13:04:05 <b>x</b>")[0] != dt.datetime(2014, 5, 1, 13, 4, 5):
        errors.append("HTML tail")
    for bad in ("???", "", None):
        if D.parse(bad) != (None, None, None, None):
            errors.append(f"unparsable {bad!r}: {D.parse(bad)}")
    if D.parse("yesterday, 15:04") != ((15, 4), "minute", 1, None):
        errors.append(f"yesterday: {D.parse('yesterday, 15:04')}")
    if D.parse("сегодня")[1:] != ("day", 0, None) or D.parse("только что")[2] != 0:
        errors.append("RU relative today")
    if D.parse("вчера, в 09:30") != ((9, 30), "minute", 1, None):
        errors.append(f"RU relative yesterday: {D.parse('вчера, в 09:30')}")
    if D.parse("пятница в 12:00") != ((12, 0), "minute", ("wd", 4), None):
        errors.append(f"weekday: {D.parse('пятница в 12:00')}")
    if D.h12("3", "pm") != 15 or D.h12("12", "pm") != 12 or D.h12("12", "am") != 0 or D.h12("3", None) != 3:
        errors.append("h12")
    with tempfile.TemporaryDirectory() as folder:
        db = os.path.join(folder, "t.sqlite")
        con = sqlite3.connect(db)
        con.execute("CREATE TABLE posts (forum TEXT, post_id INTEGER, thread_id TEXT, author TEXT, post_date_raw TEXT)")
        con.executemany("INSERT INTO posts VALUES (?,?,?,?,?)", POSTS)
        con.commit()
        con.close()
        # main() in a subprocess: it never closes its sqlite connection, and on Windows an open handle
        # would block the deletion of the temporary directory
        p = subprocess.run(
            [sys.executable, "-I", "-X", "utf8", "-m", "darkties.corpus.dates", db],
            capture_output=True,
            text=True,
            encoding="utf-8",
        )
        out = p.stdout
        if p.returncode != 0:
            errors.append(f"main exited {p.returncode}: {p.stderr[-300:]}")
            return errors
        con = sqlite3.connect(db)
        q = "SELECT rid, COALESCE(date_iso, '') || '|' || COALESCE(precision, '') || '|' || relative FROM dates"
        rows = dict(con.execute(q))
        con.close()
        want = {
            1: "2015-06-10T10:00:00|second|0",
            2: "2015-06-12T08:00:00|second|0",
            3: "2015-06-11T09:30:00|minute|1",
            4: "2015-06-12T10:00:00|minute|1",
            5: "2015-06-12T12:00:00|minute|1",
            6: "||0",
            7: "||1",
            8: "2014-12-31T15:04:00|minute|0",
        }
        if rows != want:
            errors.append(f"dates table: {rows} != {want}")
        if "MM-DD (OK)" not in out:
            errors.append("NN-NN-YYYY order check missing from the output")
    return errors


def test_dates():
    assert check_dates() == []


MUTATIONS = {
    "yesterday offset": lambda mp: mp.setitem(D.RELATIVE, "yesterday", 0),
    "pm ignored": lambda mp: mp.setattr(D, "h12", lambda h, ampm: int(h)),
    "january wrong": lambda mp: mp.setitem(D.EN, "jan", 2),
    "weekdays rotated": lambda mp: mp.setattr(D, "RU_WEEKDAYS", D.RU_WEEKDAYS[1:] + D.RU_WEEKDAYS[:1]),
}


@pytest.mark.parametrize("mutation", list(MUTATIONS))
def test_mutation_detected(monkeypatch, mutation):
    """Every mutation must change the result (a test must be able to fail); monkeypatch restores the module."""
    MUTATIONS[mutation](monkeypatch)
    assert check_dates() != []
