"""Match seed nicks to authors in the AZSecure database (first, exploratory step; docs/feasibility_tests_2026-11.md §3).
Superseded for the labels by the L1 account linking (darkties.labels.account_linking), which keeps this matching as its
types 1-2 and checks it pair by pair.

Usage:
    python -I -X utf8 -m darkties.labels.seed_matching data/seeds/seeds_v0.csv data/azsecure/azsecure.sqlite \
        data/azsecure/seed_matches.csv

Matching: exact (case-insensitive) and after normalisation (letters and digits only, at least 3 characters).
Column `authors_with_name` = how many distinct (forum, author) pairs in the whole corpus have the same normalised
name - a simple measure of how common the nick is (the more, the weaker the identity evidence; cf. Perito et al. 2011).
Prints only nicks and counts, no post content.
"""

import csv
import re
import sqlite3
import sys
from collections import defaultdict


def norm(s):
    return re.sub(r"[^0-9a-zа-яё]", "", (s or "").lower())


def main():
    seeds_csv, db, out = sys.argv[1:4]
    seeds = list(csv.DictReader(open(seeds_csv, encoding="utf-8")))
    con = sqlite3.connect(db)
    authors = con.execute(
        "SELECT forum, author, COUNT(*), MIN(post_date_raw), MAX(post_date_raw) FROM posts "
        "WHERE author IS NOT NULL AND author<>'' GROUP BY forum, author"
    ).fetchall()
    idx_e, idx_n = defaultdict(list), defaultdict(list)
    for r in authors:
        idx_e[r[1].strip().lower()].append(r)
        idx_n[norm(r[1])].append(r)
    rows = []
    for s in seeds:
        e = idx_e.get(s["nick"].strip().lower(), [])
        nn = [x for x in idx_n.get(norm(s["nick"]), []) if x not in e] if len(norm(s["nick"])) >= 3 else []
        for kind, lst in (("exact", e), ("normalized", nn)):
            for forum, a, n, d0, d1 in lst:
                rows.append(
                    {
                        "seed_nick": s["nick"],
                        "group": s["group"],
                        "group_type": s["group_type"],
                        "match": kind,
                        "forum": forum,
                        "author": a,
                        "posts": n,
                        "date_min_raw": str(d0).strip(),
                        "date_max_raw": str(d1).strip(),
                        "authors_with_name": len(idx_n.get(norm(s["nick"]), [])),
                        "nick_length": len(norm(s["nick"])),
                    }
                )
    with open(out, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]) if rows else ["none"])
        w.writeheader()
        w.writerows(rows)
    hit = len({r["seed_nick"] for r in rows})
    print(
        f"forum-author pairs in the corpus: {len(authors)}; seeds: {len(seeds)}; seeds with a hit: {hit}; "
        f"rows: {len(rows)}"
    )


if __name__ == "__main__":
    main()
