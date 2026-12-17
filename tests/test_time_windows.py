"""Tests of darkties.graphs.time_windows. Run:
    uv run pytest tests/test_time_windows.py                                  # synthetic world + mutations
    uv run pytest tests/test_time_windows.py --azsecure-dir data/azsecure     # + regression on the data: without a
                                                                              #   window files identical to graphs/
Mutation tests deliberately break the module and check that the checks detect it (a test must be able to fail).
"""

import csv
import filecmp
import os
import sqlite3
import subprocess
import sys
import tempfile

import pytest

from darkties.graphs import time_windows as G

# (forum, post_id, thread_id, author, post_seq, date)
POSTS = [
    ("f1", 1, "t1", "ala", 1, "2014-05-01"),  # thread t1 started before the 2015 window
    ("f1", 2, "t1", "bob", 2, "2015-01-10"),  # reply inside the window -> bob -> ala
    ("f1", 3, "t1", "cyd", 3, "2016-03-01"),  # after the window
    ("f1", 4, "t1", "dan", 4, None),  # undated - skipped with a window
    ("f1", 5, "t2", "bob", 1, "2015-02-01"),
    ("f1", 6, "t2", "ala", 2, "2015-12-31"),  # boundary "to 2015" inclusive -> ala -> bob
    ("f1", 7, "t2", "bob", 3, "2015-06-01"),  # self-loop - skipped
    ("f1", 8, "t2", "", 4, "2015-06-02"),  # no author - skipped
    ("exetools", 1, None, "x", 1, "2015-01-01"),
    ("exetools", 2, None, "y", 2, "2015-01-02"),
]
# quotes: (forum, quoting post_id, author, quoted, method)
QUOTES = [
    ("f1", 6, "ala", "bob", "post_id"),
    ("f1", 3, "cyd", "ala", "nick_thread"),
    ("f1", 2, "bob", "ala", "nick_forum"),
    ("f1", 4, "dan", "ala", "post_id"),
    ("exetools", 2, "y", "x", "post_id"),
]


def world(folder):
    db = os.path.join(folder, "t.sqlite")
    con = sqlite3.connect(db)
    con.execute("CREATE TABLE posts (forum, post_id, thread_id, author, post_seq)")
    con.execute("CREATE TABLE dates (rid INTEGER PRIMARY KEY, date_iso TEXT)")
    for forum, pid, tid, au, seq, d in POSTS:
        cur = con.execute("INSERT INTO posts VALUES (?,?,?,?,?)", (forum, pid, tid, au, seq))
        con.execute("INSERT INTO dates VALUES (?,?)", (cur.lastrowid, d + "T00:00:00" if d else None))
    con.commit()
    con.close()
    q = os.path.join(folder, "q.csv")
    with open(q, "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(
            [
                "forum",
                "post_id",
                "thread_id",
                "author",
                "quoted",
                "quoted_post_id",
                "nick_in_quote",
                "rule",
                "container",
                "method",
                "nick_agreement",
                "same_thread",
            ]
        )
        for forum, pid, au, qu, m in QUOTES:
            w.writerow([forum, pid, "", au, qu, "", "", "", "", m, "", ""])
    return db, q


def edges(folder, forum, var):
    p = os.path.join(folder, f"{forum}_eve_{var}.csv")
    return (
        {(r["source"], r["target"]): int(r["weight"]) for r in csv.DictReader(open(p, encoding="utf-8"))}
        if os.path.exists(p)
        else None
    )


def check_windows():
    assert G.in_window("2015-12-31T23:59:00", "2015", "2015") and not G.in_window("2016-01-01T00:00:00", None, "2015")
    assert G.in_window(None, None, None) and not G.in_window(None, "2015", None)
    with tempfile.TemporaryDirectory() as folder:
        db, q = world(folder)
        full, win = os.path.join(folder, "full"), os.path.join(folder, "window")
        G.run(db, q, full)
        G.run(db, q, win, start="2015", end="2015")
        # without a window: all replies
        assert edges(full, "f1", "b") == {("bob", "ala"): 1, ("cyd", "ala"): 1, ("dan", "ala"): 1, ("ala", "bob"): 1}
        # 2015 window: author of t1 from the history before the window (ala), cyd after the window, dan undated,
        # boundary inclusive
        assert edges(win, "f1", "b") == {("bob", "ala"): 1, ("ala", "bob"): 1}, edges(win, "f1", "b")
        # quotes: nick_forum outside the graph; in the window only post 6 (post 3 - 2016, post 4 - undated)
        assert edges(full, "f1", "a") == {("ala", "bob"): 1, ("cyd", "ala"): 1, ("dan", "ala"): 1}
        assert edges(win, "f1", "a") == {("ala", "bob"): 1}
        assert edges(win, "f1", "ab") == {("bob", "ala"): 1, ("ala", "bob"): 2}
        # forum without thread_id: no (b), (ab) = (a)
        assert edges(win, "exetools", "b") is None and edges(win, "exetools", "ab") == {("y", "x"): 1}
        rep = open(os.path.join(win, "report.txt"), encoding="utf-8").read()
        assert "undated 1" in rep and "from 2015 to 2015" in rep
        # regression: (b) without a window byte for byte as the real darkties.graphs.reply_graph on the same database
        reply_dir = os.path.join(folder, "reply_graphs")
        subprocess.run(
            [
                sys.executable,
                "-I",
                "-X",
                "utf8",
                "-m",
                "darkties.graphs.reply_graph",
                db,
                reply_dir,
                os.path.join(folder, "reply_graph_report.txt"),
            ],
            check=True,
            capture_output=True,
        )
        assert filecmp.cmp(os.path.join(reply_dir, "f1_eve_b.csv"), os.path.join(full, "f1_eve_b.csv"), shallow=False)
        # wrong date -> exit 2
        r = subprocess.run(
            [
                sys.executable,
                "-I",
                "-X",
                "utf8",
                "-m",
                "darkties.graphs.time_windows",
                "--db",
                db,
                "--quotes",
                q,
                "--dir",
                win,
                "--from",
                "15",
            ],
            capture_output=True,
        )
        assert r.returncode == 2


def test_windows():
    check_windows()


MUTATIONS = {
    "window ignored": lambda mp: mp.setattr(G, "in_window", lambda d, start, end: True),
    # quotes resolved only by nick on the forum enter the graph
    "quote methods": lambda mp: mp.setattr(G, "EDGE_METHODS_A", ("post_id", "nick_thread", "nick_forum")),
}


@pytest.mark.parametrize("mutation", list(MUTATIONS))
def test_mutation_detected(monkeypatch, mutation):
    """Every mutation must make the checks fail (a test must be able to fail); monkeypatch restores the module."""
    MUTATIONS[mutation](monkeypatch)
    with pytest.raises(AssertionError):
        check_windows()


def test_full_graphs_on_data(azsecure_dir, tmp_path):
    """Regression on the real data (needs --azsecure-dir <data>/azsecure; skipped otherwise): without a window the
    files are identical to the full graphs from darkties.graphs.reply_graph and darkties.graphs.quote_graph."""
    full_dir = os.path.join(azsecure_dir, "graphs")
    folder = str(tmp_path)
    G.run(os.path.join(azsecure_dir, "azsecure.sqlite"), os.path.join(azsecure_dir, "quotes.csv"), folder)
    files = sorted(n for n in os.listdir(folder) if n.endswith(".csv"))
    assert files, "no graph files were written"
    assert files == sorted(n for n in os.listdir(full_dir) if n.endswith(".csv")), "different set of files"
    diff = [n for n in files if not filecmp.cmp(os.path.join(folder, n), os.path.join(full_dir, n), shallow=False)]
    assert not diff, f"different from the full graphs: {diff}"
