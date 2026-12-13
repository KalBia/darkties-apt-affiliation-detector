"""Forum reply graphs within a time window (DP 4.2 - interaction graph; needed for E3 - temporal split, E5 -
transferability). The same rules as the full versions, so without a window the output is identical (regression test in
tests/test_time_windows.py):
  (b) darkties.graphs.reply_graph - V -> W when V replies in a thread started by W (Characterizing Eve, DP[18] §4.2,
      p. 7); thread author = author of the post with the smallest post_seq (tie - smallest rowid), computed from ALL
      posts of the thread, including those before the window;
  (a) darkties.graphs.quote_graph - V -> W when V explicitly quotes a post of W (methods post_id and nick_thread), from
      the ready quotes.csv;
  (ab) sum of the weights of (a) and (b).

Window: an edge is a reply/quote event dated by the replying (quoting) post - the graph gets the events dated within
[--from, --to] (ISO dates or prefixes: 2015, 2015-06, 2015-06-30; both ends inclusive). Undated posts are skipped when
a window is set and counted in the report. The choice "event date = reply date, thread author from the whole history"
- [Prediction] (a reply in the window to a thread started earlier is an interaction in the window).

Usage:
    python -I -X utf8 -m darkties.graphs.time_windows --db data/azsecure/azsecure.sqlite \
        --quotes data/azsecure/quotes.csv --dir data/azsecure/graph_windows/to_2015 \
        [--from 2010] [--to 2015] [--forums antichat,rutor]

Writes <dir>/<forum>_eve_b.csv, _eve_a.csv, _eve_ab.csv (source, target, weight) and <dir>/report.txt (parameters,
counts). No post content.
"""

import argparse
import collections
import csv
import os
import pathlib
import sqlite3
import sys

import networkx as nx

SKIP_B = {"exetools": "no thread_id", "webkill": "96% single-post threads"}  # as in darkties.graphs.reply_graph (SKIP)
EDGE_METHODS_A = ("post_id", "nick_thread")  # as in darkties.graphs.quote_graph (main graph)
HEADER = ["source", "target", "weight"]


def in_window(d, start, end):
    """d - ISO date or None; start/end - ISO prefixes or None (no limit)."""
    if start is None and end is None:
        return True
    if not d:
        return False
    return (start is None or start <= d[: len(start)]) and (end is None or d[: len(end)] <= end)


def _int(x):
    try:
        return int(x)
    except (TypeError, ValueError):
        return None


def graph_b(con, forum, start, end, L):
    thread_author = {}
    for tid, author in con.execute(
        "SELECT p.thread_id, p.author FROM posts p WHERE p.forum=? AND p.rowid = (SELECT r.rowid FROM posts r "
        "WHERE r.forum=p.forum AND r.thread_id=p.thread_id ORDER BY r.post_seq, r.rowid LIMIT 1)",
        (forum,),
    ):
        thread_author[tid] = author
    G = nx.DiGraph()
    for tid, author, d in con.execute(
        "SELECT p.thread_id, p.author, (SELECT date_iso FROM dates WHERE rid = p.rowid) FROM posts p "
        "WHERE p.forum=? AND p.author IS NOT NULL AND p.author<>''",
        (forum,),
    ):
        L["b_posts"] += 1
        if not in_window(d, start, end):
            L["b_outside_window" if d else "b_undated"] += 1
            continue
        L["b_authors"].add(author)
        w = thread_author.get(tid)
        if not w or w == author:
            continue
        if G.has_edge(author, w):
            G[author][w]["weight"] += 1
        else:
            G.add_edge(author, w, weight=1)
    return [(u, v, x["weight"]) for u, v, x in G.edges(data=True)]


def graph_a(con, rows, forum, start, end, L):
    date = {}
    if start is not None or end is not None:
        for pid, d in con.execute(
            "SELECT p.post_id, (SELECT date_iso FROM dates WHERE rid = p.rowid) FROM posts p WHERE p.forum=?", (forum,)
        ):
            date[_int(pid)] = d
    G = collections.Counter()
    for r in rows:
        if not (r["quoted"] and r["author"] and r["quoted"] != r["author"] and r["method"] in EDGE_METHODS_A):
            continue
        L["a_quotes"] += 1
        d = date.get(_int(r["post_id"])) if date else None
        if not in_window(d, start, end):
            L["a_outside_window" if d else "a_undated"] += 1
            continue
        G[(r["author"], r["quoted"])] += 1
    return sorted(G.items())


def write_edges(path, edges):
    with open(path, "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(HEADER)
        w.writerows(edges)


def run(db, quotes, folder, start=None, end=None, forums=None):
    con = sqlite3.connect(pathlib.Path(db).resolve().as_uri() + "?mode=ro", uri=True)
    os.makedirs(folder, exist_ok=True)
    by_forum = collections.defaultdict(list)
    for r in csv.DictReader(open(quotes, encoding="utf-8")):
        by_forum[r["forum"]].append(r)
    all_forums = [f for (f,) in con.execute("SELECT DISTINCT forum FROM posts ORDER BY forum")]
    report = [
        f"window: from {start or '—'} to {end or '—'} (inclusive, ISO prefixes); db {os.path.basename(db)}; "
        f"quotes {os.path.basename(quotes)}"
    ]
    for forum in forums or all_forums:
        if forum not in all_forums:
            raise SystemExit(f"unknown forum: {forum}")
        L = collections.Counter()
        L["b_authors"] = set()
        b = None
        if forum not in SKIP_B:
            b = graph_b(con, forum, start, end, L)
            write_edges(os.path.join(folder, f"{forum}_eve_b.csv"), b)
        a = graph_a(con, by_forum.get(forum, ()), forum, start, end, L)
        write_edges(os.path.join(folder, f"{forum}_eve_a.csv"), [(u, v, n) for (u, v), n in a])
        ab = collections.Counter(dict(a))
        for u, v, n in b or ():
            ab[(u, v)] += n
        write_edges(os.path.join(folder, f"{forum}_eve_ab.csv"), [(u, v, n) for (u, v), n in sorted(ab.items())])
        nodes = {x for p in ab for x in p}
        report.append(
            f"{forum}: "
            + (
                f"(b) skipped ({SKIP_B[forum]})"
                if b is None
                else f"(b) posts {L['b_posts']}, outside the window {L['b_outside_window']}, undated {L['b_undated']}, "
                f"authors in the window {len(L['b_authors'])}, edges {len(b)}"
            )
            + f"; (a) quotes in the full graph {L['a_quotes']}, outside the window {L['a_outside_window']}, "
            f"undated {L['a_undated']}, edges {len(a)}; (ab) edges {len(ab)}, nodes {len(nodes)}"
        )
    con.close()
    text = "\n".join(report)
    open(os.path.join(folder, "report.txt"), "w", encoding="utf-8").write(text + "\n")
    return text


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--db", required=True)
    ap.add_argument("--quotes", required=True, help="quotes.csv from darkties.graphs.quote_graph")
    ap.add_argument("--dir", required=True, help="output directory (not the directory of the full graphs)")
    ap.add_argument("--from", dest="start")
    ap.add_argument("--to", dest="end")
    ap.add_argument("--forums", help="comma-separated list; default all")
    a = ap.parse_args(argv)
    for x in (a.start, a.end):
        if x is not None and not (x[:4].isdigit() and len(x) in (4, 7, 10)):
            ap.error(f"date {x!r}: expected YYYY, YYYY-MM or YYYY-MM-DD")
    print(run(a.db, a.quotes, a.dir, a.start, a.end, a.forums.split(",") if a.forums else None))


if __name__ == "__main__":
    sys.exit(main())
