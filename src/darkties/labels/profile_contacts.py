"""Author contact fields (ICQ, e-mail, Jabber, Skype...) from the raw AZSecure dumps - metadata for account linking
(L1) and the contact bridge (docs/feasibility_tests_2026-12.md §4).

Usage:
    python -I -X utf8 -m darkties.labels.profile_contacts data/azsecure data/azsecure/author_contacts.csv

Reading only the `.sql` members of the archives would miss the forums stored as CSV. Here the archive members and forum
names are chosen EXACTLY as in darkties.corpus.azsecure_sqlite
(`.sql` and `.csv`, CSV on duplicates; forum = file name without "posts"), so forum names agree with the database
and with L1.

From each row only the author and the values of the contact columns are taken; post content is never read into the
output. On screen: column names of each dump and counts (rows, non-empty, distinct values, authors) - no values.
Output (file on the encrypted volume): forum, author, column, value, posts.

Method source: linking personas by a shared ICQ number and e-mail - FBI complaint 2:22-mj-00829 (C.D. Cal.),
pp. 21-22 (data/doj_indictments/DanaBot_2025/danabot_1401361.pdf).
"""

import csv
import glob
import io
import os
import re
import sys
import zipfile
from collections import Counter, defaultdict

from darkties.corpus.azsecure_sqlite import archive_members, csv_rows, forum_name, sql_rows

# contact columns are recognised by name (lower case); content columns are excluded explicitly
CONTACT_PATTERN = re.compile(r"icq|jabber|xmpp|mail|skype|msn|aim\b|yahoo|telegram|contact|\bqq\b|authorqq")
CONTENT_COLUMNS = {"flatcontent", "contentwithhtmltag", "htmlcontent", "content_html", "contenthtml", "threadtitle"}
EMPTY = {None, "", "0", 0, "null", "NULL"}


def contact_columns(columns):
    return [k for k in columns if k not in CONTENT_COLUMNS and CONTACT_PATTERN.search(k)]


def process(folder):
    """Return (counts[(forum, author, column, value)] -> posts, report: list of dicts, one per archive member)."""
    counts, report = Counter(), []
    for zp in sorted(glob.glob(os.path.join(folder, "raw", "*", "*.zip"))):
        with zipfile.ZipFile(zp) as zf:
            for m in archive_members(zf):
                forum = forum_name(m)
                fmt = "csv" if m.filename.lower().endswith(".csv") else "sql"
                entry = {
                    "forum": forum,
                    "member": m.filename,
                    "format": fmt,
                    "rows": 0,
                    "columns": [],
                    "contact": [],
                    "non_empty": Counter(),
                    "values": defaultdict(set),
                    "authors": defaultdict(set),
                }
                with zf.open(m) as raw:
                    f = io.TextIOWrapper(raw, encoding="utf-8", errors="replace", newline="" if fmt == "csv" else None)
                    for r in csv_rows(f) if fmt == "csv" else sql_rows(f):
                        if not entry["columns"]:
                            entry["columns"] = sorted(r)
                            entry["contact"] = contact_columns(entry["columns"])
                            if not entry["contact"]:
                                break  # dump without contact fields - the rest of the file is not needed
                        entry["rows"] += 1
                        author = r.get("authorname")
                        for k in entry["contact"]:
                            v = r.get(k)
                            if v in EMPTY or (isinstance(v, str) and not v.strip()):
                                continue
                            v = str(v).strip()
                            counts[(forum, author, k, v)] += 1
                            entry["non_empty"][k] += 1
                            entry["values"][k].add(v)
                            entry["authors"][k].add(author)
                report.append(entry)
    return counts, report


def main():
    folder, out = sys.argv[1], sys.argv[2]
    counts, report = process(folder)
    for e in report:
        print(f"== {e['forum']} ({e['format']}, {e['member']}): contact columns {e['contact'] or 'NONE'}")
        print(f"   all columns: {', '.join(e['columns'])}")
        for k in e["contact"]:
            print(
                f"   {k}: rows {e['rows']}, non-empty {e['non_empty'][k]}, distinct values "
                f"{len(e['values'][k])}, authors with a value {len(e['authors'][k])}",
                flush=True,
            )
    with open(out, "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(["forum", "author", "column", "value", "posts"])
        for (forum, author, col, v), n in sorted(
            counts.items(), key=lambda x: (x[0][0], str(x[0][1]).lower(), x[0][2], x[0][3])
        ):
            w.writerow([forum, author, col, v, n])
    print(f"rows (forum, author, column, value): {len(counts)} -> {out}")


if __name__ == "__main__":
    main()
