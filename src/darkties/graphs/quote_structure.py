"""Probe of the structure of quote markup in the HTML column of the AZSecure dumps, used to write the quote parser of
darkties.graphs.quote_graph (variant (a) of the graph, Characterizing Eve, DP[18] §4.2: edge V -> W when V explicitly
quotes a post of W). Report: docs/feasibility_tests_2026-12.md §5.

Usage:
    python -I -X utf8 -m darkties.graphs.quote_structure data/azsecure data/azsecure/quote_structure.txt [--top 12]

For each forum: posts with a quote marker -> HTML parsing (html.parser, nothing is executed) -> a window of tokens
around the first marker -> a SKELETON without content:
  - tags and attribute names; class/id values with digits replaced by N; style -> S;
  - href/src: only the name of the script/image file and parameter names (values -> N or V), external address -> EXT;
  - text: template words from the TEMPLATE list stay, text equal to the nick of an author of this forum -> {AUTHOR}
    (different case -> {author~}), numbers -> N, any other text -> T.
Prints the most frequent skeletons with counts and counters: how many quote windows contain {AUTHOR}, how many a link
to a post (parameter p=/postid=/post-N). Rule of 2026-11-30: no fragments of post content.
"""

import argparse
import collections
import glob
import html.parser
import io
import os
import re
import sqlite3
import zipfile

from darkties.corpus import azsecure_sqlite as AZ  # the same readers as the importer

HTML_COLUMNS = ("contentwithhtmltag", "htmlcontent", "content_html", "contenthtml")
# quote block markers from the 2026-11-30 probe (quotes_probe.py); "<blockquote" left out - in AntiChat/RuTor it wraps
# every post
MARKERS = ("bbcode_quote", "quote", "цитата", "originally posted by", "wrote:", "писал", "сообщение от")
TEMPLATE = [
    "originally posted by",
    "сообщение от",
    "цитата сообщения",
    "цитата",
    "писал(а)",
    "писала",
    "писал",
    "написал(а)",
    "написал",
    "wrote",
    "said",
    "quote",
    "code",
    "код",
    "spoiler",
    "спойлер",
    "нажмите, чтобы раскрыть",
    "click to expand",
    "посмотреть сообщение",
    "view post",
    "@",
]
TEMPLATE_RE = re.compile("(" + "|".join(re.escape(s) for s in sorted(TEMPLATE, key=len, reverse=True)) + ")", re.I)
WINDOW_BEFORE, WINDOW_AFTER = 4, 28
# attributes left out of the skeleton (JS and captions with content: title/alt can contain user text)
SKIPPED_ATTRS = {"onclick", "onmouseover", "onmouseout", "onload", "title", "alt", "target", "rel"}
POST_LINK = re.compile(r"[?&](p|postid|pid)=N|#postN|post-N|/posts/N|showpost", re.I)
PARSER_ERROR = "PARSER_ERROR"


def norm_value(name, v, authors, authors_lower):
    if v is None:
        return ""
    if name == "style":
        return "S"
    if name in ("href", "src", "action"):
        if re.match(r"^\s*(https?:)?//", v, re.I) or re.match(r"^\s*\w+:", v):
            # absolute address: keep only the name of the forum .php file (can be an internal link), the rest -> EXT
            m = re.search(r"/([\w.-]+\.php)(\?[^#]*)?(#\w*)?", v)
            if not m:
                return "EXT"
            v = m.group(0)[1:]
            pref = "EXT/"
        else:
            pref = ""
        path, _, rest = v.partition("?")
        anchor = ""
        if "#" in path:
            path, _, anchor = path.partition("#")
        if "#" in rest:
            rest, _, anchor = rest.partition("#")
        fname = path.rsplit("/", 1)[-1]
        if not re.fullmatch(r"[\w.-]{1,40}\.(php|html?|gif|png|jpe?g|svg)", fname, re.I):
            fname = (
                re.sub(r"\d+", "N", fname)
                if re.fullmatch(r"[\w-]{1,30}", fname or "") and re.search(r"(post|thread|goto)", fname, re.I)
                else ("P" if fname else "")
            )
        fname = re.sub(r"\d+", "N", fname)
        q = "&".join(
            k + "=" + ("N" if re.fullmatch(r"\d+", w) else "V")
            for k, _, w in (p.partition("=") for p in rest.split("&") if p)
            if re.fullmatch(r"\w{1,20}", k)
        )
        anc = re.sub(r"\d+", "N", anchor) if re.fullmatch(r"[\w-]{1,20}", anchor) else ("A" if anchor else "")
        return pref + fname + ("?" + q if q else "") + ("#" + anc if anc else "")
    if name in ("class", "id", "name", "type", "align", "border", "cellpadding", "cellspacing", "width", "valign"):
        v = re.sub(r"\d+", "N", v.strip())
        return v[:50] if re.fullmatch(r"[\w\s%:.-]*", v) else "V"
    return text_skeleton(v, authors, authors_lower) or "V"


def text_skeleton(t, authors, authors_lower):
    s = t.strip()
    if not s:
        return ""
    if s in authors:
        return "{AUTHOR}"
    if s.lower() in authors_lower:
        return "{author~}"
    out = []
    for piece in TEMPLATE_RE.split(s):
        if not piece:
            continue
        if TEMPLATE_RE.fullmatch(piece):
            out.append(piece.lower())
            continue
        r = piece.strip(" \t\r\n:;,.()[]-—«»\"'")
        if not r:
            chars = re.sub(r"\s+", "", piece)
            if chars:
                out.append(chars[:3])
        elif r in authors:
            out.append("{AUTHOR}")
        elif r.lower() in authors_lower:
            out.append("{author~}")
        elif re.fullmatch(r"[\d\s.,:/-]+", r):
            out.append("N")
        else:
            out.append("T")
    # merge repeated T
    res = []
    for x in out:
        if not (x == "T" and res and res[-1] == "T"):
            res.append(x)
    return " ".join(res)


class Tokens(html.parser.HTMLParser):
    def __init__(self, authors, authors_lower):
        super().__init__(convert_charrefs=True)
        self.a, self.al, self.tok, self.raw = authors, authors_lower, [], []

    def handle_starttag(self, tag, attrs):
        at = " ".join(
            f'{k}="{norm_value(k, v, self.a, self.al)}"' if v is not None else k
            for k, v in attrs
            if k not in SKIPPED_ATTRS
        )
        self.tok.append(f"<{tag}{(' ' + at) if at else ''}>")
        self.raw.append(" ".join([tag] + [f"{k}={v}" for k, v in attrs if v]).lower())

    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs)

    def handle_endtag(self, tag):
        self.tok.append(f"</{tag}>")
        self.raw.append("")

    def handle_data(self, data):
        sk = text_skeleton(data, self.a, self.al)
        if not sk:
            return
        if sk == "T" and self.tok and self.tok[-1] == "T":
            return
        self.tok.append(sk)
        self.raw.append(data.lower())


def window_skeleton(h, authors, authors_lower):
    """Return (skeleton of the window around the first quote marker, whether {AUTHOR}, whether a post link) or None."""
    p = Tokens(authors, authors_lower)
    try:
        p.feed(h)
        p.close()
    except Exception:  # noqa: BLE001 - broken HTML is counted separately
        return PARSER_ERROR
    for i, s in enumerate(p.raw):
        if any(z in s.replace("blockquote", "") for z in MARKERS):
            window = p.tok[max(0, i - WINDOW_BEFORE) : i + WINDOW_AFTER]
            sk = " ".join(window)
            return sk, ("{AUTHOR}" in sk or "{author~}" in sk), bool(POST_LINK.search(sk))
    return None


def self_test():
    authors = {"Alice", "Bob B"}
    al = {a.lower() for a in authors}
    h = (
        '<div class="quote"><b>Цитата: Alice</b> secret text 123 <a href="showthread.php?p=987#post987">x</a>'
        '<span data-author="bob b">Another secret</span><a href="https://evil.example/bad?q=password">l</a></div>'
    )
    sk, au, lk = window_skeleton(h, authors, al)
    for forbidden in ("secret", "Another", "evil", "password", "987"):
        assert forbidden not in sk, (forbidden, sk)
    assert "{AUTHOR}" in sk and "{author~}" in sk and au and lk, sk
    assert "showthread.php?p=N#postN" in sk, sk
    return sk


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("target")
    ap.add_argument("out")
    ap.add_argument("--top", type=int, default=12)
    a = ap.parse_args()
    print("self-test:", self_test())
    con = sqlite3.connect(os.path.join(a.target, "azsecure.sqlite"))
    out = []
    for z in sorted(glob.glob(os.path.join(a.target, "raw", "*", "*.zip"))):
        with zipfile.ZipFile(z) as zf:
            for m in AZ.archive_members(zf):
                forum = AZ.forum_name(m)
                fmt = "csv" if m.filename.lower().endswith(".csv") else "sql"
                authors = {
                    r[0]
                    for r in con.execute(
                        "SELECT DISTINCT author FROM posts WHERE forum=? AND author IS NOT NULL", (forum,)
                    )
                }
                authors_lower = {x.lower() for x in authors}
                n = n_mk = n_win = n_aut = n_link = n_err = 0
                patterns = collections.Counter()
                with zf.open(m) as raw:
                    f = io.TextIOWrapper(raw, encoding="utf-8", errors="replace", newline="" if fmt == "csv" else None)
                    for r in AZ.csv_rows(f) if fmt == "csv" else AZ.sql_rows(f):
                        n += 1
                        col = next((k for k in HTML_COLUMNS if k in r), None)
                        h = (r.get(col) or "") if col else ""
                        hl = h.lower()
                        if not h or not any(mk in hl.replace("blockquote", "") for mk in MARKERS):
                            continue
                        n_mk += 1
                        w = window_skeleton(h, authors, authors_lower)
                        if w is None:
                            continue
                        if w == PARSER_ERROR:
                            n_err += 1
                            continue
                        n_win += 1
                        n_aut += w[1]
                        n_link += w[2]
                        patterns[w[0]] += 1
                out.append(
                    f"\n===== {forum} ({fmt}): posts {n}; with a marker {n_mk}; quote windows {n_win}; "
                    f"with a forum author's nick in the window {n_aut}; with a post link {n_link}; "
                    f"parser errors {n_err}; distinct skeletons {len(patterns)}"
                )
                for sk, c in patterns.most_common(a.top):
                    out.append(f"  [{c}] {sk}")
                print("\n".join(out[-1 - min(a.top, len(patterns)) :]), flush=True)
    with open(a.out, "w", encoding="utf-8") as f:
        f.write("\n".join(out) + "\n")


if __name__ == "__main__":
    main()
