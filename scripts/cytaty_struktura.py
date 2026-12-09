"""A7 krok 1 — sonda struktury znaczników cytatów w kolumnie HTML zrzutów AZSecure (wariant (a) grafu, Characterizing
Eve, DP[18] §4.2: krawędź V -> W, gdy V jawnie cytuje post W).

Użycie:
    python -I -X utf8 scripts/cytaty_struktura.py dane/azsecure dane/azsecure/a7_struktura_cytatow.txt [--top 12]

Dla każdego forum: posty ze znacznikiem cytatu -> parsowanie HTML (html.parser, nic nie jest wykonywane) -> okno
tokenów wokół pierwszego znacznika -> SZKIELET bez treści:
  - tagi i nazwy atrybutów; wartości class/id z cyframi zamienionymi na N; style -> S;
  - href/src: tylko nazwa pliku skryptu/obrazka i nazwy parametrów (wartości -> N lub V), adres zewnętrzny -> EXT;
  - tekst: słowa szablonu z listy SZABLON zostają, tekst równy nickowi autora z tego forum -> {AUTOR}
    (wielkość liter inna -> {autor~}), liczby -> N, każdy inny tekst -> T.
Wypisuje najczęstsze szkielety z liczbami oraz liczniki: ile okien cytatu zawiera {AUTOR}, ile link do postu
(parametr p=/postid=/post-N). Zasada 02_ZASADY F (2026-11-30): bez fragmentów treści postów.
"""
import argparse, collections, glob, html.parser, io, os, re, sqlite3, sys, zipfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import azsecure_do_sqlite as AZ  # noqa: E402  (te same czytniki co importer)

KOL_HTML = ("contentwithhtmltag", "htmlcontent", "content_html", "contenthtml")
# znaczniki bloku cytatu z sondy 2026-11-30 (cytaty_sonda.py); "<blockquote" pominięty — w AntiChat/RuTor owija każdy post
ZNACZNIKI = ("bbcode_quote", "quote", "цитата", "originally posted by", "wrote:", "писал", "сообщение от")
SZABLON = ["originally posted by", "сообщение от", "цитата сообщения", "цитата", "писал(а)", "писала", "писал",
           "написал(а)", "написал", "wrote", "said", "quote", "code", "код", "spoiler", "спойлер", "нажмите, чтобы раскрыть",
           "click to expand", "посмотреть сообщение", "view post", "@"]
SZ_RE = re.compile("(" + "|".join(re.escape(s) for s in sorted(SZABLON, key=len, reverse=True)) + ")", re.I)
OKNO_PRZED, OKNO_PO = 4, 28
# atrybuty pomijane w szkielecie (skrypty JS i podpisy z treścią: title/alt mogą zawierać tekst użytkownika)
POMIJANE_ATR = {"onclick", "onmouseover", "onmouseout", "onload", "title", "alt", "target", "rel"}
LINK_POSTU = re.compile(r"[?&](p|postid|pid)=N|#postN|post-N|/posts/N|showpost", re.I)


def norm_wart(nazwa, v, autorzy, autorzy_l):
    if v is None:
        return ""
    if nazwa == "style":
        return "S"
    if nazwa in ("href", "src", "action"):
        if re.match(r"^\s*(https?:)?//", v, re.I) or re.match(r"^\s*\w+:", v):
            # adres bezwzględny: zostawiamy tylko nazwę pliku .php forum (to może być link wewnętrzny), resztę -> EXT
            m = re.search(r"/([\w.-]+\.php)(\?[^#]*)?(#\w*)?", v)
            if not m:
                return "EXT"
            v = m.group(0)[1:]
            pref = "EXT/"
        else:
            pref = ""
        sciezka, _, reszta = v.partition("?")
        kotwica = ""
        if "#" in sciezka:
            sciezka, _, kotwica = sciezka.partition("#")
        if "#" in reszta:
            reszta, _, kotwica = reszta.partition("#")
        plik = sciezka.rsplit("/", 1)[-1]
        if not re.fullmatch(r"[\w.-]{1,40}\.(php|html?|gif|png|jpe?g|svg)", plik, re.I):
            plik = re.sub(r"\d+", "N", plik) if re.fullmatch(r"[\w-]{1,30}", plik or "") and re.search(r"(post|thread|goto)", plik, re.I) else ("P" if plik else "")
        plik = re.sub(r"\d+", "N", plik)
        q = "&".join(k + "=" + ("N" if re.fullmatch(r"\d+", w) else "V")
                     for k, _, w in (p.partition("=") for p in reszta.split("&") if p)
                     if re.fullmatch(r"\w{1,20}", k))
        kot = re.sub(r"\d+", "N", kotwica) if re.fullmatch(r"[\w-]{1,20}", kotwica) else ("A" if kotwica else "")
        return pref + plik + ("?" + q if q else "") + ("#" + kot if kot else "")
    if nazwa in ("class", "id", "name", "type", "align", "border", "cellpadding", "cellspacing", "width", "valign"):
        v = re.sub(r"\d+", "N", v.strip())
        return v[:50] if re.fullmatch(r"[\w\s%:.-]*", v) else "V"
    return tekst_szkielet(v, autorzy, autorzy_l) or "V"


def tekst_szkielet(t, autorzy, autorzy_l):
    s = t.strip()
    if not s:
        return ""
    if s in autorzy:
        return "{AUTOR}"
    if s.lower() in autorzy_l:
        return "{autor~}"
    out = []
    for kawalek in SZ_RE.split(s):
        if not kawalek:
            continue
        if SZ_RE.fullmatch(kawalek):
            out.append(kawalek.lower())
            continue
        r = kawalek.strip(" \t\r\n:;,.()[]-—«»\"'")
        if not r:
            znaki = re.sub(r"\s+", "", kawalek)
            if znaki:
                out.append(znaki[:3])
        elif r in autorzy:
            out.append("{AUTOR}")
        elif r.lower() in autorzy_l:
            out.append("{autor~}")
        elif re.fullmatch(r"[\d\s.,:/-]+", r):
            out.append("N")
        else:
            out.append("T")
    # sklejamy powtórzenia T
    wyn = []
    for x in out:
        if not (x == "T" and wyn and wyn[-1] == "T"):
            wyn.append(x)
    return " ".join(wyn)


class Tokeny(html.parser.HTMLParser):
    def __init__(self, autorzy, autorzy_l):
        super().__init__(convert_charrefs=True)
        self.a, self.al, self.tok, self.surowe = autorzy, autorzy_l, [], []

    def handle_starttag(self, tag, attrs):
        at = " ".join(f'{k}="{norm_wart(k, v, self.a, self.al)}"' if v is not None else k for k, v in attrs
                      if k not in POMIJANE_ATR)
        self.tok.append(f"<{tag}{(' ' + at) if at else ''}>")
        self.surowe.append(" ".join([tag] + [f"{k}={v}" for k, v in attrs if v]).lower())

    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs)

    def handle_endtag(self, tag):
        self.tok.append(f"</{tag}>")
        self.surowe.append("")

    def handle_data(self, data):
        sz = tekst_szkielet(data, self.a, self.al)
        if not sz:
            return
        if sz == "T" and self.tok and self.tok[-1] == "T":
            return
        self.tok.append(sz)
        self.surowe.append(data.lower())


def szkielet_okna(h, autorzy, autorzy_l):
    """Zwraca (szkielet okna wokół pierwszego znacznika cytatu, czy {AUTOR}, czy link do postu) albo None."""
    p = Tokeny(autorzy, autorzy_l)
    try:
        p.feed(h)
        p.close()
    except Exception:  # noqa: BLE001 — zepsuty HTML liczymy osobno
        return "BŁĄD_PARSERA"
    for i, s in enumerate(p.surowe):
        if any(z in s.replace("blockquote", "") for z in ZNACZNIKI):
            okno = p.tok[max(0, i - OKNO_PRZED): i + OKNO_PO]
            sz = " ".join(okno)
            return sz, ("{AUTOR}" in sz or "{autor~}" in sz), bool(LINK_POSTU.search(sz))
    return None


def samotest():
    autorzy = {"Alice", "Bob B"}
    al = {a.lower() for a in autorzy}
    h = ('<div class="quote"><b>Цитата: Alice</b> tajny tekst 123 <a href="showthread.php?p=987#post987">x</a>'
         '<span data-author="bob b">Sekret drugi</span><a href="https://evil.example/zly?q=haslo">l</a></div>')
    sz, au, lk = szkielet_okna(h, autorzy, al)
    for zakazane in ("tajny", "Sekret", "evil", "haslo", "987"):
        assert zakazane not in sz, (zakazane, sz)
    assert "{AUTOR}" in sz and "{autor~}" in sz and au and lk, sz
    assert "showthread.php?p=N#postN" in sz, sz
    return sz


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("cel")
    ap.add_argument("wyj")
    ap.add_argument("--top", type=int, default=12)
    a = ap.parse_args()
    print("samotest:", samotest())
    con = sqlite3.connect(os.path.join(a.cel, "azsecure.sqlite"))
    out = []
    for z in sorted(glob.glob(os.path.join(a.cel, "surowe", "*", "*.zip"))):
        with zipfile.ZipFile(z) as zf:
            czl = [m for m in zf.infolist() if m.filename.lower().endswith((".sql", ".csv"))]
            nazwy = {os.path.splitext(m.filename)[0] for m in czl if m.filename.lower().endswith(".csv")}
            czl = [m for m in czl if not (m.filename.lower().endswith(".sql") and os.path.splitext(m.filename)[0] in nazwy)]
            for m in czl:
                forum = os.path.splitext(os.path.basename(m.filename))[0].lower().replace("posts", "")
                fmt = "csv" if m.filename.lower().endswith(".csv") else "sql"
                autorzy = {r[0] for r in con.execute("SELECT DISTINCT author FROM posty WHERE forum=? AND author IS NOT NULL", (forum,))}
                autorzy_l = {x.lower() for x in autorzy}
                n = n_zn = n_okno = n_aut = n_link = n_bl = 0
                wzory = collections.Counter()
                with zf.open(m) as raw:
                    f = io.TextIOWrapper(raw, encoding="utf-8", errors="replace", newline="" if fmt == "csv" else None)
                    for r in (AZ.wiersze_csv(f) if fmt == "csv" else AZ.wiersze_sql(f)):
                        n += 1
                        kol = next((k for k in KOL_HTML if k in r), None)
                        h = (r.get(kol) or "") if kol else ""
                        hl = h.lower()
                        if not h or not any(zn in hl.replace("blockquote", "") for zn in ZNACZNIKI):
                            continue
                        n_zn += 1
                        w = szkielet_okna(h, autorzy, autorzy_l)
                        if w is None:
                            continue
                        if w == "BŁĄD_PARSERA":
                            n_bl += 1
                            continue
                        n_okno += 1
                        n_aut += w[1]
                        n_link += w[2]
                        wzory[w[0]] += 1
                out.append(f"\n===== {forum} ({fmt}): postów {n}; ze znacznikiem {n_zn}; okien cytatu {n_okno}; "
                           f"z nickiem autora forum w oknie {n_aut}; z linkiem do postu {n_link}; błędy parsera {n_bl}; "
                           f"różnych szkieletów {len(wzory)}")
                for sz, c in wzory.most_common(a.top):
                    out.append(f"  [{c}] {sz}")
                print("\n".join(out[-1 - min(a.top, len(wzory)):]), flush=True)
    with open(a.wyj, "w", encoding="utf-8") as f:
        f.write("\n".join(out) + "\n")


if __name__ == "__main__":
    main()
