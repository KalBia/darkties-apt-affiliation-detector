"""Data structure profile of AZSecure per forum, checked before building the reply graphs (no post content).
Report: docs/feasibility_tests_2026-11.md §4.

Usage:
    python -I -X utf8 -m darkties.graphs.thread_profile data/azsecure/azsecure.sqlite \
        data/azsecure/thread_profile.txt

For each forum: missing thread_id / author / post_seq, distribution of posts per thread, share of single-post threads,
duplicate post_seq within a thread, date format patterns (digits -> 9, Latin letters -> a, Cyrillic -> я).
"""

import re
import sqlite3
import statistics
import sys
from collections import Counter


def pattern(s):
    s = re.sub(r"\s+", " ", str(s)).strip()
    s = re.sub(r"\d", "9", s)
    s = re.sub(r"[A-Za-z]", "a", s)
    s = re.sub(r"[А-Яа-яЁё]", "я", s)
    return re.sub(r"a+", "a", re.sub(r"я+", "я", s))


def main():
    db, out_path = sys.argv[1:3]
    con = sqlite3.connect(db)
    out = []
    for (forum,) in con.execute("SELECT DISTINCT forum FROM posts ORDER BY forum"):
        n, no_thread, no_author, no_seq = con.execute(
            "SELECT COUNT(*), SUM(thread_id IS NULL), SUM(author IS NULL OR author=''), SUM(post_seq IS NULL) "
            "FROM posts WHERE forum=?",
            (forum,),
        ).fetchone()
        sizes = [
            r[0]
            for r in con.execute(
                "SELECT COUNT(*) FROM posts WHERE forum=? AND thread_id IS NOT NULL GROUP BY thread_id", (forum,)
            )
        ]
        dup = con.execute(
            "SELECT COUNT(*) FROM (SELECT thread_id, post_seq FROM posts WHERE forum=? "
            "AND thread_id IS NOT NULL AND post_seq IS NOT NULL GROUP BY thread_id, post_seq "
            "HAVING COUNT(*)>1)",
            (forum,),
        ).fetchone()[0]
        pats = Counter(pattern(r[0]) for r in con.execute("SELECT post_date_raw FROM posts WHERE forum=?", (forum,)))
        out.append(f"\n===== {forum}: posts {n}")
        out.append(
            f"  missing: thread_id {no_thread} ({100 * no_thread / n:.1f}%), author {no_author} "
            f"({100 * no_author / n:.1f}%), post_seq {no_seq} ({100 * no_seq / n:.1f}%)"
        )
        if sizes:
            single = sum(1 for x in sizes if x == 1)
            out.append(
                f"  threads {len(sizes)}; posts/thread: median {statistics.median(sizes)}, "
                f"mean {statistics.mean(sizes):.2f}, max {max(sizes)}; single-post {single} "
                f"({100 * single / len(sizes):.1f}%)"
            )
        out.append(f"  duplicates (thread_id, post_seq): {dup}")
        out.append(f"  date formats (top 8 of {len(pats)}):")
        for w, c in pats.most_common(8):
            out.append(f"    {c:>7}  {w[:60]!r}")
    text = "\n".join(out)
    open(out_path, "w", encoding="utf-8").write(text)
    print(text)


if __name__ == "__main__":
    main()
