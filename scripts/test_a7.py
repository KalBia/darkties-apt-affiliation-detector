"""Testy parsera cytatów i rozstrzygania (a7_cytaty.py) na syntetycznym HTML zbudowanym według szkieletów z sondy
cytaty_struktura.py (2026-12-06). Uruchomienie:
    python -I -X utf8 scripts/test_a7.py
Wypisuje WSZYSTKO OK albo przerywa na pierwszym błędzie; na końcu test mutacyjny (zasada B2).
"""
import os, sqlite3, sys

TU = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, TU)
import a7_cytaty as A  # noqa: E402

XENFORO = ('<blockquote class="messageText SelectQuoteContainer ugc baseHtml">'
           '<div class="bbCodeBlock bbCodeQuote" data-author="Ala Kot"><aside><div class="attribution type">Ala Kot said:'
           ' <a href="goto/post?id=501#post-501" class="AttributionLink">&uarr;</a></div><blockquote class="quoteContainer">'
           '<div class="quote">tekst <a href="index.php?id=999">link</a></div><div class="quoteExpand">Click to expand...</div>'
           '</blockquote></aside></div>odpowiedz<div class="messageTextEndMarker">&nbsp;</div></blockquote>')
XENFORO_BEZ_LINKU = ('<blockquote class="messageText SelectQuoteContainer"><div class="bbCodeBlock bbCodeQuote" data-author="Bob">'
                     '<aside><div class="attribution type">Bob said:</div><blockquote class="quoteContainer"><div class="quote">'
                     'x <a href="viewtopic.php?p=777">l</a></div></blockquote></aside></div>y</blockquote>')
XENFORO_ANONIM = ('<blockquote class="messageText"><div class="bbCodeBlock bbCodeQuote"><aside><blockquote class="quoteContainer">'
                  '<div class="quote">x</div></blockquote></aside></div>y</blockquote>')
VB3 = ('<div id="post_message_7"><div style="margin:20px"><div class="smallfont" style="x">Quote:</div>'
       '<table cellpadding="6" cellspacing="0" border="0" width="100%"><tr><td class="alt2" style="x"><div>Originally Posted by '
       '<strong>Cezary</strong> <a href="showthread.php?p=502#post502" rel="nofollow"><img class="inlineimg" '
       'src="images/buttons/viewpost.gif" border="0" alt="View Post"></a></div><div style="font-style:italic">t</div></td></tr>'
       '</table></div>odp</div>')
VB3_ANONIM = ('<div id="post_message_8"><div style="m"><div class="smallfont">Quote:</div><table><tr><td class="alt2">'
              'tekst <a href="showthread.php?p=123">l</a></td></tr></table></div>odp</div>')
VB4 = ('<blockquote class="postcontent restore"><div class="bbcode_container"><div class="bbcode_quote"><div class="quote_container">'
       '<div class="bbcode_quote_container"></div><div class="bbcode_postedby"><img src="images/misc/quote_icon.png"> Originally Posted by '
       '<strong>Dorota</strong> <a href="showthread.php?t=1&p=503#post503" rel="nofollow"><img class="inlineimg" '
       'src="images/buttons/viewpost-right.png"></a></div><div class="message">t</div></div></div></div>odp</blockquote>')
PHPBB_ZAGN = ('<div class="content"><blockquote><div><cite><a href="./memberlist.php?mode=viewprofile&u=5">Ewa</a> wrote: '
              '<a href="./viewtopic.php?p=504#p504" data-post-id="504">&uarr;</a><div class="responsive-hide">data</div></cite>'
              '<blockquote><div><cite><a href="./memberlist.php?mode=viewprofile&u=6">Franek</a> wrote: '
              '<a href="./viewtopic.php?p=400#p400" data-post-id="400">&uarr;</a></cite>w</div></blockquote>t</div></blockquote>'
              'odp</div>')
FLUX_ZAGN = ('<div class="entry-content"><div class="quotebox"><cite>Grzegorz wrote:</cite><blockquote><div class="quotebox">'
             '<cite>Hania wrote:</cite><blockquote><p>w</p></blockquote></div><p>t</p></blockquote></div><p>odp</p></div>')
WEBKILL = '<div class="quote-box"><cite>Иван написал(а):</cite><blockquote><p>t</p></blockquote></div><p>odp</p>'
SMF = ('<div class="inner" id="msg_9"><div class="quoteheader"><div class="topslice_quote">'
       '<a href="index.php?topic=1.msg505#msg505">Цитата: Jan от 1 января</a></div></div>')
VB3_ALT2_BEZ_NAGLOWKA = ('<div id="post_message_9"><div style="m"><table><tr><td class="alt2"><div><img src="x.gif"><br>t</div>'
                         '</td></tr></table></div></div>')
XF_UKRYTE = ('<div class="bbCodeBlock bbCodeVfcHH HiddenContent"><div class="attribution type">Hidden</div><blockquote>t'
             '</blockquote></div>')
XF_PODWOJNE_ENCJE = ('<div class="bbCodeBlock bbCodeQuote" data-author="&amp;lt;Black_Ops&amp;gt;"><aside><blockquote '
                     'class="quoteContainer"><div class="quote">t</div></blockquote></aside></div>')
BEZ_CYTATU ='<blockquote class="messageText SelectQuoteContainer ugc baseHtml">zwykły post <a href="x?p=5">l</a></blockquote>'


def gora(h):
    return [(c["nick"], c["pid"]) for c in A.cytaty_html(h) if c["gora"]]


def testy():
    assert gora(XENFORO) == [("Ala Kot", 501)], gora(XENFORO)
    assert gora(XENFORO_BEZ_LINKU) == [("Bob", None)], gora(XENFORO_BEZ_LINKU)  # link użytkownika w treści ignorowany
    assert gora(XENFORO_ANONIM) == [(None, None)], gora(XENFORO_ANONIM)
    assert gora(VB3) == [("Cezary", 502)], gora(VB3)
    assert gora(VB3_ANONIM) == [(None, None)], gora(VB3_ANONIM)
    assert gora(VB4) == [("Dorota", 503)], gora(VB4)
    cs = A.cytaty_html(PHPBB_ZAGN)
    assert [(c["nick"], c["pid"], c["gora"]) for c in cs] == [("Ewa", 504, True), ("Franek", 400, False)], cs
    cs = A.cytaty_html(FLUX_ZAGN)
    assert [(c["nick"], c["gora"]) for c in cs] == [("Grzegorz", True), ("Hania", False)], cs
    assert gora(WEBKILL) == [("Иван", None)], gora(WEBKILL)
    assert gora(SMF) == [(None, 505)], gora(SMF)
    assert A.cytaty_html(VB3_ALT2_BEZ_NAGLOWKA) == [], A.cytaty_html(VB3_ALT2_BEZ_NAGLOWKA)
    assert A.cytaty_html(XF_UKRYTE) == [], A.cytaty_html(XF_UKRYTE)
    assert gora(XF_PODWOJNE_ENCJE) == [("<Black_Ops>", None)], gora(XF_PODWOJNE_ENCJE)
    assert A.cytaty_html(BEZ_CYTATU) == [], A.cytaty_html(BEZ_CYTATU)
    assert A.cytaty_html("<div><b>niezamknięte <i>tagi") == []

    # rozstrzyganie na małej bazie: wątek 1 — posty 501 (Ala Kot, seq 1), 502 (Cezary, seq 2), 600 (V, seq 3);
    # wątek 2 — 700 (Bob, seq 1); Ziutek pisze w wątku 1 dopiero po poście cytującym
    con = sqlite3.connect(":memory:")
    con.execute("CREATE TABLE posty (forum, post_id, thread_id, author, post_seq)")
    con.executemany("INSERT INTO posty VALUES ('f', ?, ?, ?, ?)",
                    [(501, 1, "Ala Kot", 1), (502, 1, "Cezary", 2), (600, 1, "V", 3), (700, 2, "Bob", 1),
                     (601, 1, "Ziutek", 4), (602, 1, "dup", 1), (603, 2, "DUP", 2)])
    F = A.Forum(con, "f")
    c = lambda nick, pid=None: {"nick": nick, "pid": pid, "gora": True, "regula": ""}  # noqa: E731
    assert F.rozstrzygnij(600, c("Ala Kot", 501)) == ("Ala Kot", "post_id", True, True)
    assert F.rozstrzygnij(600, c("Zly", 501)) == ("Ala Kot", "post_id", False, True)
    assert F.rozstrzygnij(600, c(None, 700)) == ("Bob", "post_id", None, False)
    assert F.rozstrzygnij(600, c("cezary")) == ("Cezary", "nick_watek", None, True)  # wielkość liter, jednoznaczne
    assert F.rozstrzygnij(600, c("Bob")) == ("Bob", "nick_forum", None, False)  # nie pisał w wątku
    assert F.rozstrzygnij(600, c("Ziutek")) == ("Ziutek", "nick_forum", None, False)  # pisał później
    assert F.rozstrzygnij(600, c("Dup")) == (None, "nick_brak", None, None)  # niejednoznaczne bez wielkości liter
    assert F.rozstrzygnij(600, c("Nikt")) == (None, "nick_brak", None, None)
    assert F.rozstrzygnij(600, c(None, 99999)) == (None, "pid_brak", None, None)
    assert F.rozstrzygnij(600, c(None)) == (None, "anonim", None, None)


def mutacje():
    wykryte = []
    stary = A.KLASY_KONT
    A.KLASY_KONT = stary - {"quotebox"}
    try:
        testy()
    except AssertionError:
        wykryte.append("kontener FluxBB")
    finally:
        A.KLASY_KONT = stary
    stary = A.link_atrybucji
    A.link_atrybucji = lambda t, i: True
    try:
        testy()
    except AssertionError:
        wykryte.append("dowolny link jako atrybucja")
    finally:
        A.link_atrybucji = stary
    stary = A.czy_kontener

    def szerokie_kontenery(tokeny, i):
        _, tag, at = tokeny[i]
        if tag == "td" and "alt2" in at.get("class", ""):
            return "td.alt2"
        if tag == "blockquote" and "class" not in at:
            return "blockquote"
        return stary(tokeny, i)
    A.czy_kontener = szerokie_kontenery
    try:
        testy()
    except AssertionError:
        wykryte.append("szerokie kontenery")
    finally:
        A.czy_kontener = stary
    stary = A.Forum.rozstrzygnij

    def bez_kontroli_watku(self, pid, c):
        w = stary(self, pid, c)
        return (w[0], "nick_watek", None, True) if w[1] == "nick_forum" else w
    A.Forum.rozstrzygnij = bez_kontroli_watku
    try:
        testy()
    except AssertionError:
        wykryte.append("kontrola wątku")
    finally:
        A.Forum.rozstrzygnij = stary
    assert wykryte == ["kontener FluxBB", "dowolny link jako atrybucja", "szerokie kontenery", "kontrola wątku"], \
        f"mutacje niewykryte: {wykryte}"
    return wykryte


if __name__ == "__main__":
    testy()
    print("testy: OK")
    print("mutacje wykryte:", ", ".join(mutacje()))
    testy()
    print("WSZYSTKO OK")
