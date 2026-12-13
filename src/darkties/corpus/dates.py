"""Normalise AZSecure post dates to ISO + checks (dates in many formats; docs/feasibility_tests_2026-11.md §4).

Usage:
    python -I -X utf8 -m darkties.corpus.dates data/azsecure/azsecure.sqlite

Creates (from scratch) the table `dates(rid INTEGER PRIMARY KEY, date_iso TEXT, precision TEXT, relative INTEGER)`,
where rid = rowid of the `posts` table. precision: day | minute | second. Relative dates ("Yesterday", "Сегодня",
"только что", weekday "Пятница в 12:00") are anchored at the latest absolute date of the forum (approximate collection
date - the ReadMe files give no exact date; choice without a source = [Prediction]), relative=1.
NN-NN-YYYY is read as MM-DD (vBulletin, US) - confirmed by a check in the script output.
Prints: parse coverage per forum, unknown patterns, the MM-DD vs DD-MM check, the thread truncation check.
"""

import datetime as dt
import re
import sqlite3
import sys
from collections import Counter, defaultdict

EN = {
    m: i + 1 for i, m in enumerate(["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"])
}
RU_SHORT = {
    m: i + 1 for i, m in enumerate(["янв", "фев", "мар", "апр", "май", "июн", "июл", "авг", "сен", "окт", "ноя", "дек"])
}
RU_GEN = {
    m: i + 1
    for i, m in enumerate(
        [
            "января",
            "февраля",
            "марта",
            "апреля",
            "мая",
            "июня",
            "июля",
            "августа",
            "сентября",
            "октября",
            "ноября",
            "декабря",
        ]
    )
}
RELATIVE = {"today": 0, "yesterday": 1, "сегодня": 0, "вчера": 1, "только что": 0}
RU_WEEKDAYS = ["понедельник", "вторник", "среда", "четверг", "пятница", "суббота", "воскресенье"]


def h12(h, ampm):
    h = int(h)
    if ampm:
        ampm = ampm.lower()
        if ampm == "pm" and h != 12:
            h += 12
        if ampm == "am" and h == 12:
            h = 0
    return h


def parse(s):
    """Return (datetime | None, precision, relative_day_offset | None, md_order)."""
    s = re.sub(r"\s+", " ", str(s or "")).strip().lower()
    s = re.sub(r"<.*$", "", s).strip()
    m = re.fullmatch(r"(\d{4})-(\d{2})-(\d{2}) (\d{2}):(\d{2}):(\d{2})", s)
    if m:
        y, mo, d, H, M, S = map(int, m.groups())
        return dt.datetime(y, mo, d, H, M, S), "second", None, None
    m = re.fullmatch(r"(\d{1,2})\.(\d{2})\.(\d{4})(?:, (\d{1,2}):(\d{2}))?", s)
    if m:
        d, mo, y = int(m[1]), int(m[2]), int(m[3])
        if m[4]:
            return dt.datetime(y, mo, d, int(m[4]), int(m[5])), "minute", None, None
        return dt.datetime(y, mo, d), "day", None, None
    m = re.fullmatch(r"(\d{1,2}) ([a-z]{3}) (\d{4})", s)
    if m and m[2] in EN:
        return dt.datetime(int(m[3]), EN[m[2]], int(m[1])), "day", None, None
    m = re.fullmatch(r"(\d{1,2}) ([а-я]{3})\.? (\d{4})", s)
    if m and m[2] in RU_SHORT:
        return dt.datetime(int(m[3]), RU_SHORT[m[2]], int(m[1])), "day", None, None
    m = re.fullmatch(r"(\d{2})-(\d{2})-(\d{4}),(?:\s?(\d{1,2}):(\d{2})\s?(am|pm)?)?", s)
    if m:  # vBulletin US: MM-DD-YYYY (verified by the order check)
        mo, d, y = int(m[1]), int(m[2]), int(m[3])
        if m[4]:
            return dt.datetime(y, mo, d, h12(m[4], m[6]), int(m[5])), "minute", None, (m[1], m[2])
        return dt.datetime(y, mo, d), "day", None, (m[1], m[2])
    m = re.fullmatch(r"([a-z]{3})[a-z]* (\d{1,2})(?:st|nd|rd|th)?, (\d{4}),? (?:at )?(\d{1,2}):(\d{2}) ?(am|pm)", s)
    if m and m[1] in EN:
        return dt.datetime(int(m[3]), EN[m[1]], int(m[2]), h12(m[4], m[6]), int(m[5])), "minute", None, None
    m = re.fullmatch(r"([а-я]+) (\d{1,2}), (\d{4}), (\d{1,2}):(\d{2}):(\d{2}) ?(am|pm)", s)
    if m and m[1] in RU_GEN:
        return (
            dt.datetime(int(m[3]), RU_GEN[m[1]], int(m[2]), h12(m[4], m[7]), int(m[5]), int(m[6])),
            "second",
            None,
            None,
        )
    m = re.fullmatch(
        r"(today|yesterday|сегодня|вчера|только что),?\s?(?:(?:at |в )?(\d{1,2}):(\d{2})(?::(\d{2}))?\s?(am|pm)?)?", s
    )
    if m:
        t = (h12(m[2], m[5]), int(m[3])) if m[2] else (0, 0)
        return t, ("minute" if m[2] else "day"), RELATIVE[m[1]], None
    m = re.fullmatch(r"(понедельник|вторник|среда|четверг|пятница|суббота|воскресенье),? в (\d{1,2}):(\d{2})", s)
    if m:  # weekday = the last such day before the anchor
        return (int(m[2]), int(m[3])), "minute", ("wd", RU_WEEKDAYS.index(m[1])), None
    return None, None, None, None


def main():
    db = sys.argv[1]
    con = sqlite3.connect(db)
    con.execute("DROP TABLE IF EXISTS dates")
    con.execute("CREATE TABLE dates (rid INTEGER PRIMARY KEY, date_iso TEXT, precision TEXT, relative INTEGER)")
    rows, rel, unknown = [], [], defaultdict(Counter)
    order = defaultdict(lambda: [0, 0])  # forum -> [first>12, second>12]
    latest = {}
    for rid, forum, s in con.execute("SELECT rowid, forum, post_date_raw FROM posts"):
        d, prec, off, md = parse(s)
        if md:
            order[forum][0] += int(md[0]) > 12
            order[forum][1] += int(md[1]) > 12
        if d is None:
            unknown[forum][re.sub(r"\d", "9", re.sub(r"\s+", " ", str(s)).strip())[:40]] += 1
            rows.append((rid, None, None, 0))
        elif off is not None:
            rel.append((rid, forum, d, prec, off))
        else:
            rows.append((rid, d.isoformat(), prec, 0))
            if forum not in latest or d > latest[forum]:
                latest[forum] = d
    for rid, forum, (H, M), prec, off in rel:
        anchor = latest.get(forum)
        if anchor is None:
            rows.append((rid, None, None, 1))
            continue
        if isinstance(off, tuple):  # ("wd", weekday 0=Monday)
            off = (anchor.weekday() - off[1]) % 7
        d = (anchor - dt.timedelta(days=off)).replace(hour=H, minute=M, second=0)
        rows.append((rid, d.isoformat(), prec, 1))
    con.executemany("INSERT INTO dates VALUES (?,?,?,?)", rows)
    con.commit()

    print("forum | posts | parsed | relative | unparsable | date range")
    for forum, n, ok, wz, mn, mx in con.execute(
        "SELECT p.forum, COUNT(*), SUM(d.date_iso IS NOT NULL), SUM(d.relative), MIN(d.date_iso), MAX(d.date_iso) "
        "FROM posts p JOIN dates d ON d.rid=p.rowid GROUP BY p.forum ORDER BY p.forum"
    ):
        print(f"{forum:15s} {n:>7} {ok:>7} ({100 * ok / n:5.1f}%) {wz:>5} {n - ok:>6}  {str(mn)[:10]} … {str(mx)[:10]}")
    print("\nNN-NN-YYYY order check (how often the first / second field > 12):")
    for f, (a, b) in order.items():
        print(f"  {f}: first>12 {a}, second>12 {b}  -> {'MM-DD (OK)' if a == 0 and b > 0 else 'CHECK'}")
    if unknown:
        print("\nunparsable patterns (top):")
        for f, c in unknown.items():
            print(f"  {f}: {c.most_common(4)}")
    print("\nthread truncation check (number of threads of length 18, 19, 20, 21):")
    for f in ("crackingfire", "hackhound", "antichat", "rutor"):
        lengths = Counter(
            r[0] for r in con.execute("SELECT COUNT(*) FROM posts WHERE forum=? GROUP BY thread_id", (f,))
        )
        print(f"  {f}: {[lengths.get(k, 0) for k in (18, 19, 20, 21)]}")


if __name__ == "__main__":
    main()
