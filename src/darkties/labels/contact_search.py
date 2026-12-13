"""Contact-identifier bridge: searches the AZSecure posts for known ICQ / Jabber / e-mail identifiers
(docs/feasibility_tests_2026-12.md §4).

Usage:
    python -I -X utf8 -m darkties.labels.contact_search --azsecure data/azsecure --db data/azsecure/azsecure.sqlite \
        --contacts data/seeds/manual_contacts.csv data/ofac/ofac_cyber_contacts.csv \
        --out data/azsecure/contact_matches.csv

Input:
- raw dumps data/azsecure/raw/*/*.zip (members chosen as in the converter - corpus.azsecure_sqlite.archive_members);
  searched fields: flatcontent, contentwithhtmltag, signature, threadtitle;
- identifier files with the columns actor_id, type (icq / email / jabber), identifier, source (other columns ignored);
- optionally the SQLite database (post dates from the `dates` table).

Matching:
- e-mail / Jabber: case-insensitive; "@" also as an HTML entity, [at], (at), {at}, " at "; the dot in the domain also
  as an entity, [dot], (dot); addresses hidden by a script (e.g. Cloudflare "[email protected]") cannot be found;
  boundaries: no letter, digit, ".", "_", "-" before the identifier; no letter, digit, "_", "-" after it;
- ICQ: digits with an optional separator (space, "-") between them, not as part of a longer number; the flag
  `icq_context` = the same post mentions "icq", "uin", "ася", "аська" (7-9 digits can be a coincidence).

Prints and writes ONLY metadata: forum, author, post id, thread id, date, fields with a hit, type, identifier,
actor_id, source, context flag - no text fragments (rule of 2026-11-30).
"""

import argparse
import csv
import glob
import io
import os
import pathlib
import re
import sqlite3
import zipfile
from collections import defaultdict

from darkties.corpus.azsecure_sqlite import archive_members, csv_rows, forum_name, sql_rows

FIELDS = ["flatcontent", "contentwithhtmltag", "signature", "threadtitle"]
TYPES = {"icq", "email", "jabber"}
AT = r"\s*(?:@|&#64;|&#x40;|\[at\]|\(at\)|\{at\})\s*|\s+at\s+"
DOT = r"(?:\.|&#46;|\s*\[dot\]\s*|\s*\(dot\)\s*)"
ICQ_CONTEXT = re.compile(r"icq|\buin\b|\bаськ\w*|\bас(?:я|и|е|ю|ей)\b", re.I)  # ася/асю/аську... = colloquial ICQ


def pattern(kind, ident):
    """Regular expression for an identifier (see the module docstring)."""
    if kind == "icq":
        digits = re.sub(r"\D", "", ident)
        return re.compile(r"(?<!\d)" + r"[-\s]?".join(digits) + r"(?!\d)")
    local, dom = ident.lower().split("@", 1)
    dom_re = DOT.join(re.escape(c) for c in dom.split("."))
    return re.compile(r"(?<![\w.\-])" + re.escape(local) + r"(?:" + AT + r")" + dom_re + r"(?![\w\-])", re.I)


def prefilter(kind, ident):
    """Cheap filter before the regex: a fragment that must occur in the text (lower case)."""
    if kind == "icq":
        return re.sub(r"\D", "", ident)[:3]
    return ident.lower().split("@", 1)[0]


def read_contacts(paths):
    contacts = []
    for p in paths:
        with open(p, encoding="utf-8-sig", newline="") as f:
            for r in csv.DictReader(f):
                kind, ident = r["type"].strip().lower(), r["identifier"].strip()
                if kind not in TYPES:
                    raise SystemExit(f"{p}: unknown type {kind!r}")
                contacts.append(
                    {
                        "actor_id": r.get("actor_id", "").strip(),
                        "type": kind,
                        "identifier": ident,
                        "source": r.get("source", "").strip(),
                        "re": pattern(kind, ident),
                        "pre": prefilter(kind, ident),
                    }
                )
    return contacts


def search(folder, contacts):
    """List of hits: dicts with post metadata (no text)."""
    hits = []
    for zp in sorted(glob.glob(os.path.join(folder, "raw", "*", "*.zip"))):
        with zipfile.ZipFile(zp) as zf:
            for m in archive_members(zf):
                forum = forum_name(m)
                fmt = "csv" if m.filename.lower().endswith(".csv") else "sql"
                n = 0
                with zf.open(m) as raw:
                    f = io.TextIOWrapper(raw, encoding="utf-8", errors="replace", newline="" if fmt == "csv" else None)
                    for r in csv_rows(f) if fmt == "csv" else sql_rows(f):
                        texts = {p: str(r[p]) for p in FIELDS if r.get(p)}
                        if not texts:
                            continue
                        lower = {p: t.lower() for p, t in texts.items()}
                        whole = " ".join(lower.values())
                        for k in contacts:
                            if k["pre"] not in whole:
                                continue
                            fields = [p for p, t in texts.items() if k["pre"] in lower[p] and k["re"].search(t)]
                            if fields:
                                n += 1
                                hits.append(
                                    {
                                        "forum": forum,
                                        "author": r.get("authorname"),
                                        "post_id": r.get("postid"),
                                        "thread_id": r.get("threadid"),
                                        "fields": "+".join(fields),
                                        "type": k["type"],
                                        "identifier": k["identifier"],
                                        "actor_id": k["actor_id"],
                                        "source": k["source"],
                                        "icq_context": int(bool(ICQ_CONTEXT.search(whole)))
                                        if k["type"] == "icq"
                                        else "",
                                    }
                                )
                print(f"{forum:16s} {fmt}: hits {n}", flush=True)
    return hits


def add_dates(hits, db):
    con = sqlite3.connect(pathlib.Path(db).resolve().as_uri() + "?mode=ro", uri=True)
    try:
        for t in hits:
            w = con.execute(
                "SELECT d.date_iso FROM posts p LEFT JOIN dates d ON d.rid = p.rowid "
                "WHERE p.forum=? AND p.author=? AND p.post_id=?",
                (t["forum"], t["author"], t["post_id"]),
            ).fetchone()
            t["date"] = (w[0] if w else None) or ""
    finally:
        con.close()


COLUMNS = [
    "forum",
    "author",
    "post_id",
    "thread_id",
    "date",
    "fields",
    "type",
    "identifier",
    "actor_id",
    "source",
    "icq_context",
]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--azsecure", required=True)
    ap.add_argument("--contacts", nargs="+", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--db")
    a = ap.parse_args()
    contacts = read_contacts(a.contacts)
    print(f"identifiers: {len(contacts)} (with actor_id: {sum(bool(k['actor_id']) for k in contacts)})")
    hits = search(a.azsecure, contacts)
    if a.db:
        add_dates(hits, a.db)
    with open(a.out, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, COLUMNS, extrasaction="ignore", lineterminator="\n")
        w.writeheader()
        for t in sorted(
            hits, key=lambda t: (t["identifier"], t["forum"], str(t["author"]).lower(), str(t.get("date")))
        ):
            w.writerow({k: t.get(k, "") for k in COLUMNS})
    # summary: identifier -> (forum, author) -> number of posts, dates, fields
    groups = defaultdict(list)
    for t in hits:
        groups[(t["identifier"], t["actor_id"], t["forum"], t["author"])].append(t)
    accounts_per_ident = defaultdict(set)
    for ident, _, forum, author in groups:
        accounts_per_ident[ident].add((forum, author))
    print(f"hits (post x identifier): {len(hits)}; pairs (identifier, account): {len(groups)}")
    for (ident, actor, forum, author), ts in sorted(groups.items(), key=lambda x: (x[0][0], x[0][2], str(x[0][3]))):
        dates = sorted(t.get("date", "") for t in ts if t.get("date"))
        fields = sorted({p for t in ts for p in t["fields"].split("+")})
        ctx = sum(1 for t in ts if t["icq_context"] == 1)
        print(
            f"  {ident} [{actor or 'outside labels'}] @ {forum}:{author} - posts {len(ts)}, "
            f"dates {dates[0][:10] if dates else '?'}…{dates[-1][:10] if dates else '?'}, fields {fields}, "
            f"accounts with this identifier {len(accounts_per_ident[ident])}"
            + (f", with ICQ context {ctx}" if ts[0]["type"] == "icq" else "")
        )
    print(f"-> {a.out}")


if __name__ == "__main__":
    main()
