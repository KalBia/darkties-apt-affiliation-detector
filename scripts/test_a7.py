"""Tests of the quote parser and resolution (a7_quotes.py) on synthetic HTML built after the skeletons from the probe
quotes_structure.py (2026-12-06). Run:
    python -I -X utf8 scripts/test_a7.py
Prints ALL OK or stops at the first error; at the end a mutation test (rule B2).
"""
import os, sqlite3, sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import a7_quotes as A  # noqa: E402

XENFORO = ('<blockquote class="messageText SelectQuoteContainer ugc baseHtml">'
           '<div class="bbCodeBlock bbCodeQuote" data-author="Ala Kot"><aside><div class="attribution type">Ala Kot said:'
           ' <a href="goto/post?id=501#post-501" class="AttributionLink">&uarr;</a></div><blockquote class="quoteContainer">'
           '<div class="quote">text <a href="index.php?id=999">link</a></div><div class="quoteExpand">Click to expand...</div>'
           '</blockquote></aside></div>reply<div class="messageTextEndMarker">&nbsp;</div></blockquote>')
XENFORO_NO_LINK = ('<blockquote class="messageText SelectQuoteContainer"><div class="bbCodeBlock bbCodeQuote" data-author="Bob">'
                   '<aside><div class="attribution type">Bob said:</div><blockquote class="quoteContainer"><div class="quote">'
                   'x <a href="viewtopic.php?p=777">l</a></div></blockquote></aside></div>y</blockquote>')
XENFORO_ANON = ('<blockquote class="messageText"><div class="bbCodeBlock bbCodeQuote"><aside><blockquote class="quoteContainer">'
                '<div class="quote">x</div></blockquote></aside></div>y</blockquote>')
VB3 = ('<div id="post_message_7"><div style="margin:20px"><div class="smallfont" style="x">Quote:</div>'
       '<table cellpadding="6" cellspacing="0" border="0" width="100%"><tr><td class="alt2" style="x"><div>Originally Posted by '
       '<strong>Cezary</strong> <a href="showthread.php?p=502#post502" rel="nofollow"><img class="inlineimg" '
       'src="images/buttons/viewpost.gif" border="0" alt="View Post"></a></div><div style="font-style:italic">t</div></td></tr>'
       '</table></div>re</div>')
VB3_ANON = ('<div id="post_message_8"><div style="m"><div class="smallfont">Quote:</div><table><tr><td class="alt2">'
            'text <a href="showthread.php?p=123">l</a></td></tr></table></div>re</div>')
VB4 = ('<blockquote class="postcontent restore"><div class="bbcode_container"><div class="bbcode_quote"><div class="quote_container">'
       '<div class="bbcode_quote_container"></div><div class="bbcode_postedby"><img src="images/misc/quote_icon.png"> Originally Posted by '
       '<strong>Dorota</strong> <a href="showthread.php?t=1&p=503#post503" rel="nofollow"><img class="inlineimg" '
       'src="images/buttons/viewpost-right.png"></a></div><div class="message">t</div></div></div></div>re</blockquote>')
PHPBB_NESTED = ('<div class="content"><blockquote><div><cite><a href="./memberlist.php?mode=viewprofile&u=5">Ewa</a> wrote: '
                '<a href="./viewtopic.php?p=504#p504" data-post-id="504">&uarr;</a><div class="responsive-hide">date</div></cite>'
                '<blockquote><div><cite><a href="./memberlist.php?mode=viewprofile&u=6">Franek</a> wrote: '
                '<a href="./viewtopic.php?p=400#p400" data-post-id="400">&uarr;</a></cite>w</div></blockquote>t</div></blockquote>'
                're</div>')
FLUX_NESTED = ('<div class="entry-content"><div class="quotebox"><cite>Grzegorz wrote:</cite><blockquote><div class="quotebox">'
               '<cite>Hania wrote:</cite><blockquote><p>w</p></blockquote></div><p>t</p></blockquote></div><p>re</p></div>')
WEBKILL = '<div class="quote-box"><cite>Иван написал(а):</cite><blockquote><p>t</p></blockquote></div><p>re</p>'
SMF = ('<div class="inner" id="msg_9"><div class="quoteheader"><div class="topslice_quote">'
       '<a href="index.php?topic=1.msg505#msg505">Цитата: Jan от 1 января</a></div></div>')
VB3_ALT2_NO_HEADER = ('<div id="post_message_9"><div style="m"><table><tr><td class="alt2"><div><img src="x.gif"><br>t</div>'
                      '</td></tr></table></div></div>')
XF_HIDDEN = ('<div class="bbCodeBlock bbCodeVfcHH HiddenContent"><div class="attribution type">Hidden</div><blockquote>t'
             '</blockquote></div>')
XF_DOUBLE_ENTITIES = ('<div class="bbCodeBlock bbCodeQuote" data-author="&amp;lt;Black_Ops&amp;gt;"><aside><blockquote '
                      'class="quoteContainer"><div class="quote">t</div></blockquote></aside></div>')
NO_QUOTE = '<blockquote class="messageText SelectQuoteContainer ugc baseHtml">ordinary post <a href="x?p=5">l</a></blockquote>'


def top(h):
    return [(c["nick"], c["pid"]) for c in A.html_quotes(h) if c["top"]]


def tests():
    assert top(XENFORO) == [("Ala Kot", 501)], top(XENFORO)
    assert top(XENFORO_NO_LINK) == [("Bob", None)], top(XENFORO_NO_LINK)  # a user link inside the content is ignored
    assert top(XENFORO_ANON) == [(None, None)], top(XENFORO_ANON)
    assert top(VB3) == [("Cezary", 502)], top(VB3)
    assert top(VB3_ANON) == [(None, None)], top(VB3_ANON)
    assert top(VB4) == [("Dorota", 503)], top(VB4)
    cs = A.html_quotes(PHPBB_NESTED)
    assert [(c["nick"], c["pid"], c["top"]) for c in cs] == [("Ewa", 504, True), ("Franek", 400, False)], cs
    cs = A.html_quotes(FLUX_NESTED)
    assert [(c["nick"], c["top"]) for c in cs] == [("Grzegorz", True), ("Hania", False)], cs
    assert top(WEBKILL) == [("Иван", None)], top(WEBKILL)
    assert top(SMF) == [(None, 505)], top(SMF)
    assert A.html_quotes(VB3_ALT2_NO_HEADER) == [], A.html_quotes(VB3_ALT2_NO_HEADER)
    assert A.html_quotes(XF_HIDDEN) == [], A.html_quotes(XF_HIDDEN)
    assert top(XF_DOUBLE_ENTITIES) == [("<Black_Ops>", None)], top(XF_DOUBLE_ENTITIES)
    assert A.html_quotes(NO_QUOTE) == [], A.html_quotes(NO_QUOTE)
    assert A.html_quotes("<div><b>unclosed <i>tags") == []

    # resolution on a small database: thread 1 - posts 501 (Ala Kot, seq 1), 502 (Cezary, seq 2), 600 (V, seq 3);
    # thread 2 - 700 (Bob, seq 1); Ziutek writes in thread 1 only after the quoting post
    con = sqlite3.connect(":memory:")
    con.execute("CREATE TABLE posts (forum, post_id, thread_id, author, post_seq)")
    con.executemany("INSERT INTO posts VALUES ('f', ?, ?, ?, ?)",
                    [(501, 1, "Ala Kot", 1), (502, 1, "Cezary", 2), (600, 1, "V", 3), (700, 2, "Bob", 1),
                     (601, 1, "Ziutek", 4), (602, 1, "dup", 1), (603, 2, "DUP", 2)])
    F = A.Forum(con, "f")
    c = lambda nick, pid=None: {"nick": nick, "pid": pid, "top": True, "rule": ""}  # noqa: E731
    assert F.resolve(600, c("Ala Kot", 501)) == ("Ala Kot", "post_id", True, True)
    assert F.resolve(600, c("Wrong", 501)) == ("Ala Kot", "post_id", False, True)
    assert F.resolve(600, c(None, 700)) == ("Bob", "post_id", None, False)
    assert F.resolve(600, c("cezary")) == ("Cezary", "nick_thread", None, True)  # case, unambiguous
    assert F.resolve(600, c("Bob")) == ("Bob", "nick_forum", None, False)  # did not write in the thread
    assert F.resolve(600, c("Ziutek")) == ("Ziutek", "nick_forum", None, False)  # wrote later
    assert F.resolve(600, c("Dup")) == (None, "nick_missing", None, None)  # ambiguous without case
    assert F.resolve(600, c("Nobody")) == (None, "nick_missing", None, None)
    assert F.resolve(600, c(None, 99999)) == (None, "pid_missing", None, None)
    assert F.resolve(600, c(None)) == (None, "anonymous", None, None)


def mutations():
    detected = []
    old = A.CONTAINER_CLASSES
    A.CONTAINER_CLASSES = old - {"quotebox"}
    try:
        tests()
    except AssertionError:
        detected.append("FluxBB container")
    finally:
        A.CONTAINER_CLASSES = old
    old = A.attribution_link
    A.attribution_link = lambda t, i: True
    try:
        tests()
    except AssertionError:
        detected.append("any link as attribution")
    finally:
        A.attribution_link = old
    old = A.is_container

    def broad_containers(tokens, i):
        _, tag, at = tokens[i]
        if tag == "td" and "alt2" in at.get("class", ""):
            return "td.alt2"
        if tag == "blockquote" and "class" not in at:
            return "blockquote"
        return old(tokens, i)
    A.is_container = broad_containers
    try:
        tests()
    except AssertionError:
        detected.append("broad containers")
    finally:
        A.is_container = old
    old = A.Forum.resolve

    def no_thread_check(self, pid, c):
        w = old(self, pid, c)
        return (w[0], "nick_thread", None, True) if w[1] == "nick_forum" else w
    A.Forum.resolve = no_thread_check
    try:
        tests()
    except AssertionError:
        detected.append("thread check")
    finally:
        A.Forum.resolve = old
    assert detected == ["FluxBB container", "any link as attribution", "broad containers", "thread check"], \
        f"mutations not detected: {detected}"
    return detected


if __name__ == "__main__":
    tests()
    print("tests: OK")
    print("mutations detected:", ", ".join(mutations()))
    tests()
    print("ALL OK")
