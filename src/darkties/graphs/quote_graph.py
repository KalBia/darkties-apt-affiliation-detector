"""Quote graph: variant (a) of the reply graph according to Characterizing Eve (Pastrana et al., RAID 2018, DP[18]
§4.2, p. 7): edge V -> W when V explicitly quotes a post of W. Complements variant (b) from darkties.graphs.reply_graph
(V replies in a thread started by W). Report: docs/feasibility_tests_2026-12.md §5.

Usage:
    python -I -X utf8 -m darkties.graphs.quote_graph data/azsecure

Reads the HTML column (contentWithHTMLTag) from the raw dumps (data/azsecure/raw/*/*.zip; the same ZIP members as
darkties.corpus.azsecure_sqlite) and post metadata from azsecure.sqlite. Writes:
  data/azsecure/quotes.csv               - one row per top-level quote (identifiers and nicks, no content);
  data/azsecure/graphs/<forum>_eve_a.csv  - edges source, target, weight (resolved quotes, no self-loops);
  data/azsecure/graphs/<forum>_eve_ab.csv - combined graph: sum of the weights of (a) and (b) from <forum>_eve_b.csv
                                            (darkties.graphs.reply_graph - run it first; without graph b, (ab) = (a));
  data/azsecure/quote_graph_report.txt   - numeric report.

Recognition rules (from the markup structure probe darkties.graphs.quote_structure, 2026-12-06):
  XenForo (antichat, rutor, crackingfire): container class~bbCodeQuote, nick in data-author, link a.AttributionLink;
  vBulletin 3 (crackingarena, exetools): container td.alt2, text "Originally Posted by" + <strong>nick</strong> +
    a href p=N/#postN;
  vBulletin 4 (garage4hackers): container div.bbcode_quote, div.bbcode_postedby as above;
  phpBB (silkroad): container <blockquote> without a class, <cite><a memberlist>nick</a> wrote: <a data-post-id=N>;
  FluxBB/punBB (wallstreet, webkill): container div.quotebox / div.quote-box, <cite>nick wrote:/написал(а):</cite>;
  SMF (damagelab): container div.quoteheader, link #msgN.
Only a top-level quote gives an edge (a quote inside a quote is a relation between people other than the post author).

Resolving the quoted W (in order):
  1. identifier of the quoted post from the link -> author of that post in azsecure.sqlite (method post_id);
  2. otherwise nick -> account with the same name (exact, then case-insensitive) that wrote in this thread earlier than
     the quoting post (method nick_thread);
  3. the nick exists on the forum but did not write earlier in the thread -> method nick_forum (separate column, NOT in
     the main graph);
  4. the rest -> unresolved.
Independent check: for quotes with a link and a nick - agreement of the nick with the author of the linked post.
Rule of 2026-11-30: only identifiers, nicks and counts go to files and to the screen, no content.
"""

import collections
import csv
import glob
import html
import html.parser
import io
import os
import re
import sqlite3
import sys
import zipfile

from darkties.corpus import azsecure_sqlite as AZ

MAIN_GRAPH_METHODS = ("post_id", "nick_thread")  # resolving methods 1-2 above; nick_forum is not in the main graph
HTML_COLUMNS = ("contentwithhtmltag", "htmlcontent", "content_html", "contenthtml")
VOID = {"br", "img", "hr", "input", "meta", "link", "wbr", "col", "area", "base", "param", "source"}
CONTAINER_CLASSES = {"bbcodequote", "bbcode_quote", "quotebox", "quote-box", "quoteheader"}
PID_RE = re.compile(r"(?:[?&](?:p|id|postid|pid)=|#post-?|/posts?/|#msg|#p)(\d+)", re.I)
VB_RE = re.compile(r"(originally posted by|сообщение от)\s*:?", re.I)
SUFFIX_RE = re.compile(r"\s*(wrote|said|написал\(а\)|написала|написал|писал\(а\)|писала|писал)\s*:?\s*$", re.I)
PROFILE_RE = re.compile(r"memberlist\.php|member\.php|profile|/members?/", re.I)
VB_HEADER_RE = re.compile(r"(quote|цитата)\s*:?", re.I)
QUOTES_HEADER = [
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
GRAPH_HEADER = ["source", "target", "weight"]


class _Tok(html.parser.HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.t = []

    def handle_starttag(self, tag, attrs):
        self.t.append(("s", tag, {k: (v or "") for k, v in attrs}))
        if tag in VOID:
            self.t.append(("e", tag, None))

    def handle_startendtag(self, tag, attrs):
        self.t.append(("s", tag, {k: (v or "") for k, v in attrs}))
        self.t.append(("e", tag, None))

    def handle_endtag(self, tag):
        if tag not in VOID:
            self.t.append(("e", tag, None))

    def handle_data(self, data):
        if data.strip():
            self.t.append(("t", data, None))


def tokenize(h):
    p = _Tok()
    p.feed(h)
    p.close()
    return p.t


def is_container(tokens, i):
    """Description of the quote container (tag.template class) for the opening token i, or None.
    td.alt2 (vBulletin 3) only after the header "Quote:/Цитата:" - without it these are other blocks (diagnosis
    2026-12-06: 4456 false ones in CrackingArena); <blockquote> without a class only with <cite> right after it
    (phpBB) - otherwise it is XenForo hidden content (CrackingFire) or indentation (Xakepok)."""
    _, tag, at = tokens[i]
    classes = set(at.get("class", "").lower().split())
    if classes & CONTAINER_CLASSES:
        return f"{tag}.{sorted(classes & CONTAINER_CLASSES)[0]}"
    if tag == "td" and "alt2" in classes:
        before = tokens[max(0, i - 6) : i]
        return "td.alt2" if any(t[0] == "t" and VB_HEADER_RE.fullmatch(t[1].strip()) for t in before) else None
    if tag == "blockquote" and "class" not in at:
        return "blockquote" if any(t[0] == "s" and t[1] == "cite" for t in tokens[i + 1 : i + 4]) else None
    return None


def attribution_link(tokens, i):
    """Whether <a> at token i is the attribution link of a quote (not a link pasted by the user inside the quote)."""
    at = tokens[i][2]
    href = at.get("href", "").lower()
    if "attributionlink" in at.get("class", "").lower() or at.get("data-post-id") or "#msg" in href:
        return True
    if re.search(r"#post-?\d+$", href):
        return True
    nxt = tokens[i + 1] if i + 1 < len(tokens) else None
    return bool(nxt and nxt[0] == "s" and nxt[1] == "img" and "viewpost" in nxt[2].get("src", "").lower())


def quotes(tokens):
    """List of quotes in a post: dict(top=bool, nick=str|None, pid=int|None, rule=str)."""
    stack, result = [], []  # stack: (tag, index of the quote record or None)

    def current():
        for _, r in reversed(stack):
            if r is not None:
                return result[r]
        return None

    i = 0
    while i < len(tokens):
        kind, a, at = tokens[i]
        if kind == "s":
            rec = None
            cont = is_container(tokens, i)
            if cont:
                # a classless blockquote inside a quotebox (FluxBB) is the content of the same quote, not a new quote
                if not (a == "blockquote" and current() is not None and not current()["bq"]):
                    depth = sum(1 for _, r in stack if r is not None)
                    result.append(
                        {
                            "top": depth == 0,
                            "nick": None,
                            "pid": None,
                            "rule": "",
                            "container": cont,
                            "bq": cont == "blockquote",
                            "tok": i,
                        }
                    )
                    rec = len(result) - 1
                    if at.get("data-author"):
                        result[rec]["nick"], result[rec]["rule"] = at["data-author"].strip(), "xenforo"
            c = current() if rec is None else result[rec]
            if c is not None and a == "a" and c["pid"] is None and attribution_link(tokens, i):
                m = PID_RE.search(at.get("href", ""))
                pid = at.get("data-post-id") or (m.group(1) if m else None)
                if pid and pid.isdigit():
                    c["pid"] = int(pid)
                    c["rule"] = c["rule"] or "link"
            if c is not None and a == "cite" and c["nick"] is None:
                # collect text up to </cite>; nick from a profile link or from the text without the suffix "wrote:"
                j, texts, from_profile = i + 1, [], None
                while j < len(tokens) and not (tokens[j][0] == "e" and tokens[j][1] == "cite"):
                    tj = tokens[j]
                    if tj[0] == "s" and tj[1] == "a":
                        if PROFILE_RE.search(tj[2].get("href", "")) and j + 1 < len(tokens) and tokens[j + 1][0] == "t":
                            from_profile = from_profile or tokens[j + 1][1].strip()
                        m = PID_RE.search(tj[2].get("href", ""))
                        pid = tj[2].get("data-post-id") or (
                            m.group(1) if m and not PROFILE_RE.search(tj[2].get("href", "")) else None
                        )
                        if pid and c["pid"] is None:
                            c["pid"] = int(pid)
                    elif tj[0] == "t" and not (
                        j > 0
                        and tokens[j - 1][0] == "s"
                        and tokens[j - 1][1] == "a"
                        and not PROFILE_RE.search(tokens[j - 1][2].get("href", ""))
                    ):
                        texts.append(tj[1])
                    j += 1
                if from_profile:
                    c["nick"] = from_profile
                else:
                    s = SUFFIX_RE.sub("", " ".join(x.strip() for x in texts)).strip()
                    c["nick"] = s or None
                c["rule"] = "cite"
            if a not in VOID:
                stack.append((a, rec))
        elif kind == "e":
            for k in range(len(stack) - 1, -1, -1):
                if stack[k][0] == a:
                    del stack[k:]
                    break
        else:  # text
            c = current()
            m = VB_RE.search(a) if c is not None else None
            if m and c["nick"] is None:
                rest = a[m.end() :].strip()
                if rest:
                    c["nick"] = rest
                else:  # nick in the next <strong>/<b> (up to 4 tokens further)
                    for j in range(i + 1, min(i + 5, len(tokens))):
                        if tokens[j][0] == "t":
                            if tokens[j - 1][0] == "s" and tokens[j - 1][1] in ("strong", "b"):
                                c["nick"] = tokens[j][1].strip()
                            break
                c["rule"] = "vbulletin"
        i += 1
    for c in result:
        del c["bq"]
        if c["nick"]:  # some dumps encode entities twice (&amp;lt;) - the parser removes only one layer
            c["nick"] = html.unescape(c["nick"]).strip() or None
    return result


def html_quotes(h):
    try:
        return quotes(tokenize(h))
    except Exception:  # noqa: BLE001 - broken HTML counts as no quotes
        return None


def read_dumps(target):
    """Generator of (forum, post_id, html) from the raw ZIPs (the same member choice as
    darkties.corpus.azsecure_sqlite)."""
    for z in sorted(glob.glob(os.path.join(target, "raw", "*", "*.zip"))):
        with zipfile.ZipFile(z) as zf:
            for m in AZ.archive_members(zf):
                forum = AZ.forum_name(m)
                fmt = "csv" if m.filename.lower().endswith(".csv") else "sql"
                with zf.open(m) as raw:
                    f = io.TextIOWrapper(raw, encoding="utf-8", errors="replace", newline="" if fmt == "csv" else None)
                    for r in AZ.csv_rows(f) if fmt == "csv" else AZ.sql_rows(f):
                        col = next((k for k in HTML_COLUMNS if k in r), None)
                        yield forum, r.get("postid"), (r.get(col) or "") if col else ""


def int_or_none(x):
    """int(x), or None when x is empty or not an integer (post ids and positions in the dumps)."""
    try:
        return int(x)
    except (TypeError, ValueError):
        return None


class Forum:
    """Post metadata of one forum from azsecure.sqlite needed to resolve quotes."""

    def __init__(self, con, forum):
        self.post = {}  # post_id -> (thread_id, author, post_seq)
        self.first = {}  # (thread_id, author) -> smallest post_seq
        self.authors, self.authors_lower = set(), collections.defaultdict(set)
        for pid, tid, au, seq in con.execute(
            "SELECT post_id, thread_id, author, post_seq FROM posts WHERE forum=?", (forum,)
        ):
            pid, seq = int_or_none(pid), int_or_none(seq)
            self.post[pid] = (tid, au, seq)
            if au:
                self.authors.add(au)
                self.authors_lower[au.lower()].add(au)
                k = (tid, au)
                if tid is not None and seq is not None and (k not in self.first or seq < self.first[k]):
                    self.first[k] = seq

    def account(self, nick):
        if nick in self.authors:
            return nick
        cand = self.authors_lower.get(nick.lower(), set())
        return next(iter(cand)) if len(cand) == 1 else None

    def resolve(self, quoting_pid, c):
        """Return (quoted author | None, method, nick agreement with the author of the linked post: True/False/None,
        same thread)."""
        tid, author, seq = self.post.get(quoting_pid, (None, None, None))
        if c["pid"] is not None and c["pid"] in self.post:
            ctid, cau, _ = self.post[c["pid"]]
            agree = None if not c["nick"] else (c["nick"].lower() == (cau or "").lower())
            return cau, "post_id", agree, ctid == tid
        if c["nick"]:
            k = self.account(c["nick"])
            if k is None:
                return None, "nick_missing", None, None
            p = self.first.get((tid, k))
            if p is not None and seq is not None and p < seq:
                return k, "nick_thread", None, True
            return k, "nick_forum", None, False
        return None, "anonymous" if c["pid"] is None else "pid_missing", None, None


def main():
    target = sys.argv[1]
    con = sqlite3.connect(os.path.join(target, "azsecure.sqlite"))
    folder = os.path.join(target, "graphs")
    os.makedirs(folder, exist_ok=True)
    report, forums = [], {}
    with open(os.path.join(target, "quotes.csv"), "w", encoding="utf-8", newline="") as fo:
        wr = csv.writer(fo)
        wr.writerow(QUOTES_HEADER)
        cur, F, L, G = None, None, None, None

        def close():
            if cur is None:
                return
            with open(os.path.join(folder, f"{cur}_eve_a.csv"), "w", encoding="utf-8", newline="") as fg:
                w = csv.writer(fg)
                w.writerow(GRAPH_HEADER)
                w.writerows((u, v, n) for (u, v), n in sorted(G.items()))
            forums[cur] = (L, G)

        for forum, pid_raw, h in read_dumps(target):
            if forum != cur:
                close()
                cur, F, L, G = forum, Forum(con, forum), collections.Counter(), collections.Counter()
                print(f"{forum}...", flush=True)
            L["posts"] += 1
            if not h:
                continue
            cs = html_quotes(h)
            if cs is None:
                L["parser_error"] += 1
                continue
            if not cs:
                continue
            L["posts_with_quote"] += 1
            pid = int_or_none(pid_raw)
            tid, author, _ = F.post.get(pid, (None, None, None))
            for c in cs:
                if not c["top"]:
                    L["nested_quote"] += 1
                    continue
                L["quote"] += 1
                L["with_nick"] += c["nick"] is not None
                L["with_link"] += c["pid"] is not None
                w, method, agree, thread = F.resolve(pid, c)
                L["m_" + method] += 1
                if agree is not None:
                    L["check_n"] += 1
                    L["check_agree"] += agree
                if method == "post_id":
                    L["pid_same_thread"] += bool(thread)
                wr.writerow(
                    [
                        forum,
                        pid,
                        tid,
                        author,
                        w,
                        c["pid"],
                        c["nick"],
                        c["rule"],
                        c["container"],
                        method,
                        "" if agree is None else int(agree),
                        "" if thread is None else int(thread),
                    ]
                )
                if w and author and w != author and method in MAIN_GRAPH_METHODS:
                    G[(author, w)] += 1
                elif w and w == author:
                    L["self_loop"] += 1
        close()

    for forum, (L, G) in forums.items():
        b = os.path.join(folder, f"{forum}_eve_b.csv")
        pairs_b, AB = set(), collections.Counter(G)
        if os.path.exists(b):
            with open(b, encoding="utf-8") as f:
                for r in csv.DictReader(f):
                    pairs_b.add(frozenset((r["source"], r["target"])))
                    AB[(r["source"], r["target"])] += int(r["weight"])
        # combined graph (a)+(b) - both forms of reply from DP[18] §4.2; weight = quotes + replies in the thread
        with open(os.path.join(folder, f"{forum}_eve_ab.csv"), "w", encoding="utf-8", newline="") as fg:
            w = csv.writer(fg)
            w.writerow(GRAPH_HEADER)
            w.writerows((u, v, n) for (u, v), n in sorted(AB.items()))
        new = sum(1 for (u, v) in G if frozenset((u, v)) not in pairs_b)
        nodes = {x for p in G for x in p}
        k_n = L["check_n"]
        report.append(
            f"\n===== {forum}: posts {L['posts']}; with a quote {L['posts_with_quote']}; top-level quotes "
            f"{L['quote']} (nested skipped {L['nested_quote']}); parser errors {L['parser_error']}\n"
            f"  with a nick {L['with_nick']}, with a link to a post {L['with_link']}\n"
            f"  method: post_id {L['m_post_id']} (same thread {L['pid_same_thread']}), "
            f"nick_thread {L['m_nick_thread']}, nick_forum (outside the graph) {L['m_nick_forum']}, "
            f"nick without an account {L['m_nick_missing']}, link to a post outside the dump {L['m_pid_missing']}, "
            f"anonymous {L['m_anonymous']}; self-loops {L['self_loop']}\n"
            f"  check: nick in the quote = author of the linked post: {L['check_agree']}/{k_n}"
            + (f" ({100 * L['check_agree'] / k_n:.1f}%)" if k_n else "")
            + "\n"
            f"  graph (a): edges {len(G)}, sum of weights {sum(G.values())}, nodes {len(nodes)}; pairs absent from "
            f"graph (b) (undirected) {new}"
            + (f" ({100 * new / len(G):.1f}%)" if G else "")
            + (" [no graph b]" if not pairs_b else "")
        )
    text = "".join(report)
    with open(os.path.join(target, "quote_graph_report.txt"), "w", encoding="utf-8") as f:
        f.write(text.lstrip() + "\n")
    print(text)


if __name__ == "__main__":
    main()
