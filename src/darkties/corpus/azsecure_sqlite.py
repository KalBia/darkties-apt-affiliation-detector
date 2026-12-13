"""Convert AZSecure dumps (MySQL dump / CSV inside ZIP) into one SQLite database with a unified `posts` table.

Usage:
    python -I -X utf8 -m darkties.corpus.azsecure_sqlite data/azsecure

Streams from data/azsecure/raw/*/*.zip (no extraction to disk) and writes data/azsecure/azsecure.sqlite.
The data is treated as untrusted: text parsing only, nothing is executed. The HTML column is skipped.
"""

import csv
import glob
import io
import os
import re
import sqlite3
import sys
import time
import zipfile

FIELDS = [
    "forum",
    "post_id",
    "thread_id",
    "thread_title",
    "subforum",
    "author",
    "author_join_date",
    "author_membership",
    "author_reputation",
    "post_date_raw",
    "post_seq",
    "content_flat",
]
COLUMN_MAP = {  # source column name (lower case) -> unified field
    "postid": "post_id",
    "threadid": "thread_id",
    "threadtitle": "thread_title",
    "subforum": "subforum",
    "authorname": "author",
    "postauthorjoindate": "author_join_date",
    "postauthormembership": "author_membership",
    "authorreputation": "author_reputation",
    "postdate": "post_date_raw",
    "postdatetime": "post_date_raw",
    "postsequence": "post_seq",
    "flatcontent": "content_flat",
}
TOKEN = re.compile(r"'(?:[^'\\]|\\.)*'|NULL|-?\d+(?:\.\d+)?(?:[eE][-+]?\d+)?|\(|\)|,", re.S)
ESC = {"0": "\0", "n": "\n", "r": "\r", "t": "\t", "Z": "\x1a", "b": "\b"}


def sql_str(tok):
    s = tok[1:-1]
    return re.sub(r"\\(.)", lambda m: ESC.get(m.group(1), m.group(1)), s, flags=re.S)


def sql_value(tok):
    if tok == "NULL":
        return None
    if tok[0] == "'":
        return sql_str(tok)
    return int(tok) if re.fullmatch(r"-?\d+", tok) else float(tok)


def sql_rows(f):
    """Yield dicts from the INSERT statements of a MySQL dump (streamed text)."""
    columns = None
    buf = ""
    for line in f:
        if columns is None or line.startswith("CREATE TABLE"):
            buf += line
            if line.strip().endswith(";") and "CREATE TABLE" in buf:
                columns = re.findall(r"^\s*`(\w+)`\s+\w+", buf, re.M)
                buf = ""
            elif not line.startswith("CREATE TABLE") and "CREATE TABLE" not in buf:
                buf = ""
            continue
        if not line.startswith("INSERT INTO"):
            continue
        text = line[line.index("VALUES") + 6 :]
        while not text.rstrip().endswith(";"):  # statement split over several lines
            nxt = next(f, None)
            if nxt is None:
                break
            text += nxt
        rec, depth = [], 0
        for m in TOKEN.finditer(text):
            t = m.group(0)
            if t == "(":
                depth += 1
                if depth == 1:
                    rec = []
            elif t == ")":
                depth -= 1
                if depth == 0:
                    yield dict(zip([k.lower() for k in columns], rec, strict=False))
            elif t == ",":
                continue
            elif depth == 1:
                rec.append(sql_value(t))


def csv_rows(f):
    csv.field_size_limit(2**31 - 1)
    for r in csv.DictReader(f):
        yield {k.lower(): (v if v != "" else None) for k, v in r.items() if k}


def unify(forum, r):
    out = {p: None for p in FIELDS}
    out["forum"] = forum
    for k, v in r.items():
        if k in COLUMN_MAP and out[COLUMN_MAP[k]] is None:
            out[COLUMN_MAP[k]] = v
    return out


def archive_members(zf):
    """Archive members to read: .sql and .csv; when the same dataset exists in both formats, only the CSV."""
    members = [m for m in zf.infolist() if m.filename.lower().endswith((".sql", ".csv"))]
    csv_names = {os.path.splitext(m.filename)[0] for m in members if m.filename.lower().endswith(".csv")}
    return [
        m for m in members if not (m.filename.lower().endswith(".sql") and os.path.splitext(m.filename)[0] in csv_names)
    ]


def forum_name(member):
    """Forum name = member file name without extension and without "posts", lower case."""
    return os.path.splitext(os.path.basename(member.filename))[0].lower().replace("posts", "")


def main():
    target = sys.argv[1]
    db = os.path.join(target, "azsecure.sqlite")
    if os.path.exists(db):
        os.remove(db)
    con = sqlite3.connect(db)
    con.execute(f"CREATE TABLE posts ({', '.join(FIELDS)})")
    con.execute("CREATE TABLE sources (forum, zip_file, member, format, post_count)")
    insert = f"INSERT INTO posts VALUES ({','.join('?' * len(FIELDS))})"
    for z in sorted(glob.glob(os.path.join(target, "raw", "*", "*.zip"))):
        with zipfile.ZipFile(z) as zf:
            for m in archive_members(zf):
                forum = forum_name(m)
                fmt = "csv" if m.filename.lower().endswith(".csv") else "sql"
                t0, n = time.time(), 0
                with zf.open(m) as raw:
                    f = io.TextIOWrapper(raw, encoding="utf-8", errors="replace", newline="" if fmt == "csv" else None)
                    gen = csv_rows(f) if fmt == "csv" else sql_rows(f)
                    batch = []
                    for r in gen:
                        u = unify(forum, r)
                        batch.append(tuple(u[p] for p in FIELDS))
                        if len(batch) >= 5000:
                            con.executemany(insert, batch)
                            n += len(batch)
                            batch = []
                    con.executemany(insert, batch)
                    n += len(batch)
                con.execute(
                    "INSERT INTO sources VALUES (?,?,?,?,?)", (forum, os.path.relpath(z, target), m.filename, fmt, n)
                )
                con.commit()
                print(f"{forum:16s} {fmt}  posts: {n:>9,}  ({time.time() - t0:.0f} s)", flush=True)
    print("indexes...", flush=True)
    con.execute("CREATE INDEX i_author ON posts(forum, author)")
    con.execute("CREATE INDEX i_thread ON posts(forum, thread_id, post_seq)")
    con.execute("CREATE INDEX i_author_lower ON posts(lower(author))")
    con.commit()
    con.close()


if __name__ == "__main__":
    main()
