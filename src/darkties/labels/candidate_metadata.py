"""Metadata profile of seed candidates for the review by hand - no post content (docs/feasibility_tests_2026-11.md §3,
docs/feasibility_tests_2026-12.md §2).

Usage:
    python -I -X utf8 -m darkties.labels.candidate_metadata data/azsecure/azsecure.sqlite \
        data/azsecure/candidate_metadata.txt NICK@FORUM [NICK@FORUM ...]

For every (author, forum) pair: number of posts, rank, join date, range of (raw) dates, top subforums and top thread
titles. Author matched case-insensitively.
"""

import sqlite3
import sys
from collections import Counter


def main():
    db, out_path, pairs = sys.argv[1], sys.argv[2], sys.argv[3:]
    con = sqlite3.connect(db)
    out = []
    for p in pairs:
        nick, forum = p.rsplit("@", 1)
        rows = con.execute(
            "SELECT author, subforum, thread_title, post_date_raw, author_membership, author_join_date, "
            "author_reputation FROM posts WHERE forum=? AND lower(author)=lower(?)",
            (forum, nick),
        ).fetchall()
        out.append(f"\n===== {nick} @ {forum}: {len(rows)} posts")
        if not rows:
            continue
        authors = Counter(r[0] for r in rows)
        out.append(f"  author(s): {dict(authors)}")
        out.append(
            f"  rank: {Counter(r[4] for r in rows).most_common(2)}; "
            f"joined: {Counter(r[5] for r in rows).most_common(2)}; "
            f"reputation: {Counter(r[6] for r in rows).most_common(2)}"
        )
        dates = sorted(str(r[3]).strip() for r in rows if r[3])
        out.append(f"  dates (raw, sorted as text - indicative only): {dates[:3]} … {dates[-3:]}")
        out.append(f"  subforums: {Counter(r[1] for r in rows).most_common(5)}")
        for t, n in Counter(r[2] for r in rows).most_common(8):
            out.append(f"    [{n}] {str(t)[:110]}")
    text = "\n".join(out)
    open(out_path, "w", encoding="utf-8").write(text)
    print(text)


if __name__ == "__main__":
    main()
