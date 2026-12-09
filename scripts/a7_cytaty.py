"""A7 kroki 2–3: wariant (a) grafu odpowiedzi wg Characterizing Eve (Pastrana i in., RAID 2018, DP[18] §4.2, s. 7):
krawędź V -> W, gdy V jawnie cytuje post W. Uzupełnia wariant (b) z w12_graf.py (V odpowiada w wątku założonym przez W).

Użycie:
    python -I -X utf8 scripts/a7_cytaty.py dane/azsecure

Czyta kolumnę HTML (contentWithHTMLTag) z surowych zrzutów (dane/azsecure/surowe/*/*.zip; tych samych członków ZIP co
azsecure_do_sqlite.py) i metadane postów z azsecure.sqlite. Zapisuje:
  dane/azsecure/a7_cytaty.csv          — jeden wiersz na cytat najwyższego poziomu (identyfikatory i nicki, bez treści);
  dane/azsecure/grafy/<forum>_eve_a.csv — krawędzie zrodlo, cel, waga (cytaty rozstrzygnięte, bez pętli własnych);
  dane/azsecure/grafy/<forum>_eve_ab.csv — graf łączny: suma wag (a) i (b) z <forum>_eve_b.csv (w12_graf.py — uruchomić
                                          wcześniej; gdy brak grafu b, (ab) = (a));
  dane/azsecure/a7_cytaty.txt          — raport liczbowy.

Reguły rozpoznawania (z sondy struktury znaczników cytaty_struktura.py, 2026-12-06):
  XenForo (antichat, rutor, crackingfire): kontener class~bbCodeQuote, nick w data-author, link a.AttributionLink;
  vBulletin 3 (crackingarena, exetools): kontener td.alt2, tekst "Originally Posted by" + <strong>nick</strong> + a href p=N/#postN;
  vBulletin 4 (garage4hackers): kontener div.bbcode_quote, div.bbcode_postedby jak wyżej;
  phpBB (silkroad): kontener <blockquote> bez klasy, <cite><a memberlist>nick</a> wrote: <a data-post-id=N>;
  FluxBB/punBB (wallstreet, webkill): kontener div.quotebox / div.quote-box, <cite>nick wrote:/написал(а):</cite>;
  SMF (damagelab): kontener div.quoteheader, link #msgN.
Krawędź daje tylko cytat najwyższego poziomu (cytat w cytacie to relacja między innymi osobami niż autor postu).

Rozstrzyganie cytowanego W (kolejność):
  1. identyfikator cytowanego postu z linku -> autor tego postu w azsecure.sqlite (metoda post_id);
  2. inaczej nick -> konto o tej samej nazwie (dokładnie, potem bez wielkości liter), które pisało w tym wątku wcześniej
     niż cytujący post (metoda nick_watek; kontrola z planu A7 krok 3);
  3. nick istnieje na forum, ale nie pisał wcześniej w wątku -> metoda nick_forum (osobna kolumna, NIE w grafie głównym);
  4. reszta -> nierozstrzygnięte.
Kontrola niezależna: dla cytatów z linkiem i nickiem — zgodność nicka z autorem postu wskazanego linkiem.
Zasada 02_ZASADY F (2026-11-30): do plików i na ekran trafiają tylko identyfikatory, nicki i liczby, bez treści.
"""
import collections, csv, glob, html, html.parser, io, os, re, sqlite3, sys, zipfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import azsecure_do_sqlite as AZ  # noqa: E402

KOL_HTML = ("contentwithhtmltag", "htmlcontent", "content_html", "contenthtml")
PUSTE = {"br", "img", "hr", "input", "meta", "link", "wbr", "col", "area", "base", "param", "source"}
KLASY_KONT = {"bbcodequote", "bbcode_quote", "quotebox", "quote-box", "quoteheader"}
PID_RE = re.compile(r"(?:[?&](?:p|id|postid|pid)=|#post-?|/posts?/|#msg|#p)(\d+)", re.I)
VB_RE = re.compile(r"(originally posted by|сообщение от)\s*:?", re.I)
SUFIKS_RE = re.compile(r"\s*(wrote|said|написал\(а\)|написала|написал|писал\(а\)|писала|писал)\s*:?\s*$", re.I)
PROFIL_RE = re.compile(r"memberlist\.php|member\.php|profile|/members?/", re.I)
NAGLOWEK_VB_RE = re.compile(r"(quote|цитата)\s*:?", re.I)


class _Tok(html.parser.HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.t = []

    def handle_starttag(self, tag, attrs):
        self.t.append(("s", tag, {k: (v or "") for k, v in attrs}))
        if tag in PUSTE:
            self.t.append(("e", tag, None))

    def handle_startendtag(self, tag, attrs):
        self.t.append(("s", tag, {k: (v or "") for k, v in attrs}))
        self.t.append(("e", tag, None))

    def handle_endtag(self, tag):
        if tag not in PUSTE:
            self.t.append(("e", tag, None))

    def handle_data(self, data):
        if data.strip():
            self.t.append(("t", data, None))


def tokenizuj(h):
    p = _Tok()
    p.feed(h)
    p.close()
    return p.t


def czy_kontener(tokeny, i):
    """Opis kontenera cytatu (tag.klasa szablonu) dla tokenu otwierającego i albo None.
    td.alt2 (vBulletin 3) tylko po nagłówku "Quote:/Цитата:" — bez niego to inne bloki (diagnoza 2026-12-06: 4456
    fałszywych w CrackingArena); <blockquote> bez klasy tylko z <cite> zaraz za nim (phpBB) — bez tego to ukryta treść
    XenForo (CrackingFire) albo wcięcia (Xakepok)."""
    _, tag, at = tokeny[i]
    klasy = set(at.get("class", "").lower().split())
    if klasy & KLASY_KONT:
        return f"{tag}.{sorted(klasy & KLASY_KONT)[0]}"
    if tag == "td" and "alt2" in klasy:
        przed = tokeny[max(0, i - 6): i]
        return "td.alt2" if any(t[0] == "t" and NAGLOWEK_VB_RE.fullmatch(t[1].strip()) for t in przed) else None
    if tag == "blockquote" and "class" not in at:
        return "blockquote" if any(t[0] == "s" and t[1] == "cite" for t in tokeny[i + 1: i + 4]) else None
    return None


def link_atrybucji(tokeny, i):
    """Czy <a> w tokenie i to link atrybucji cytatu (a nie link wklejony przez użytkownika w treści cytatu)."""
    at = tokeny[i][2]
    href = at.get("href", "").lower()
    if "attributionlink" in at.get("class", "").lower() or at.get("data-post-id") or "#msg" in href:
        return True
    if re.search(r"#post-?\d+$", href):
        return True
    nast = tokeny[i + 1] if i + 1 < len(tokeny) else None
    return bool(nast and nast[0] == "s" and nast[1] == "img" and "viewpost" in nast[2].get("src", "").lower())


def cytaty(tokeny):
    """Lista cytatów w poście: dict(gora=bool, nick=str|None, pid=int|None, regula=str)."""
    stos, wynik = [], []  # stos: (tag, indeks rekordu cytatu albo None)

    def biezacy():
        for _, r in reversed(stos):
            if r is not None:
                return wynik[r]
        return None

    i = 0
    while i < len(tokeny):
        typ, a, at = tokeny[i]
        if typ == "s":
            rec = None
            kont = czy_kontener(tokeny, i)
            if kont:
                # blockquote bez klasy wewnątrz quotebox (FluxBB) to treść tego samego cytatu, nie nowy cytat
                if not (a == "blockquote" and biezacy() is not None and not biezacy()["bq"]):
                    glebokosc = sum(1 for _, r in stos if r is not None)
                    wynik.append({"gora": glebokosc == 0, "nick": None, "pid": None, "regula": "", "kontener": kont,
                                  "bq": kont == "blockquote", "tok": i})
                    rec = len(wynik) - 1
                    if at.get("data-author"):
                        wynik[rec]["nick"], wynik[rec]["regula"] = at["data-author"].strip(), "xenforo"
            c = biezacy() if rec is None else wynik[rec]
            if c is not None and a == "a" and c["pid"] is None and link_atrybucji(tokeny, i):
                m = PID_RE.search(at.get("href", ""))
                pid = at.get("data-post-id") or (m.group(1) if m else None)
                if pid and pid.isdigit():
                    c["pid"] = int(pid)
                    c["regula"] = c["regula"] or "link"
            if c is not None and a == "cite" and c["nick"] is None:
                # zbieramy tekst do </cite>; nick z linku do profilu albo z tekstu bez sufiksu "wrote:"
                j, teksty, z_profilu = i + 1, [], None
                while j < len(tokeny) and not (tokeny[j][0] == "e" and tokeny[j][1] == "cite"):
                    tj = tokeny[j]
                    if tj[0] == "s" and tj[1] == "a":
                        if PROFIL_RE.search(tj[2].get("href", "")) and j + 1 < len(tokeny) and tokeny[j + 1][0] == "t":
                            z_profilu = z_profilu or tokeny[j + 1][1].strip()
                        m = PID_RE.search(tj[2].get("href", ""))
                        pid = tj[2].get("data-post-id") or (m.group(1) if m and not PROFIL_RE.search(tj[2].get("href", "")) else None)
                        if pid and c["pid"] is None:
                            c["pid"] = int(pid)
                    elif tj[0] == "t" and not (j > 0 and tokeny[j - 1][0] == "s" and tokeny[j - 1][1] == "a"
                                               and not PROFIL_RE.search(tokeny[j - 1][2].get("href", ""))):
                        teksty.append(tj[1])
                    j += 1
                if z_profilu:
                    c["nick"] = z_profilu
                else:
                    s = SUFIKS_RE.sub("", " ".join(x.strip() for x in teksty)).strip()
                    c["nick"] = s or None
                c["regula"] = "cite"
            if a not in PUSTE:
                stos.append((a, rec))
        elif typ == "e":
            for k in range(len(stos) - 1, -1, -1):
                if stos[k][0] == a:
                    del stos[k:]
                    break
        else:  # tekst
            c = biezacy()
            m = VB_RE.search(a) if c is not None else None
            if m and c["nick"] is None:
                reszta = a[m.end():].strip()
                if reszta:
                    c["nick"] = reszta
                else:  # nick w następnym <strong>/<b> (do 4 tokenów dalej)
                    for j in range(i + 1, min(i + 5, len(tokeny))):
                        if tokeny[j][0] == "t":
                            if tokeny[j - 1][0] == "s" and tokeny[j - 1][1] in ("strong", "b"):
                                c["nick"] = tokeny[j][1].strip()
                            break
                c["regula"] = "vbulletin"
        i += 1
    for c in wynik:
        del c["bq"]
        if c["nick"]:  # część zrzutów koduje encje podwójnie (&amp;lt;) — parser zdejmuje tylko jedną warstwę
            c["nick"] = html.unescape(c["nick"]).strip() or None
    return wynik


def cytaty_html(h):
    try:
        return cytaty(tokenizuj(h))
    except Exception:  # noqa: BLE001 — uszkodzony HTML liczymy jako brak cytatów
        return None


def czytaj_zrzuty(cel):
    """Generator (forum, post_id, html) z surowych ZIP-ów (ten sam wybór członków co azsecure_do_sqlite.py)."""
    for z in sorted(glob.glob(os.path.join(cel, "surowe", "*", "*.zip"))):
        with zipfile.ZipFile(z) as zf:
            czl = [m for m in zf.infolist() if m.filename.lower().endswith((".sql", ".csv"))]
            nazwy = {os.path.splitext(m.filename)[0] for m in czl if m.filename.lower().endswith(".csv")}
            czl = [m for m in czl if not (m.filename.lower().endswith(".sql") and os.path.splitext(m.filename)[0] in nazwy)]
            for m in czl:
                forum = os.path.splitext(os.path.basename(m.filename))[0].lower().replace("posts", "")
                fmt = "csv" if m.filename.lower().endswith(".csv") else "sql"
                with zf.open(m) as raw:
                    f = io.TextIOWrapper(raw, encoding="utf-8", errors="replace", newline="" if fmt == "csv" else None)
                    for r in (AZ.wiersze_csv(f) if fmt == "csv" else AZ.wiersze_sql(f)):
                        kol = next((k for k in KOL_HTML if k in r), None)
                        yield forum, r.get("postid"), (r.get(kol) or "") if kol else ""


def _int(x):
    try:
        return int(x)
    except (TypeError, ValueError):
        return None


class Forum:
    """Metadane postów jednego forum z azsecure.sqlite potrzebne do rozstrzygania cytatów."""

    def __init__(self, con, forum):
        self.post = {}  # post_id -> (thread_id, author, post_seq)
        self.pierwszy = {}  # (thread_id, author) -> najmniejszy post_seq
        self.autorzy, self.autorzy_l = set(), collections.defaultdict(set)
        for pid, tid, au, seq in con.execute("SELECT post_id, thread_id, author, post_seq FROM posty WHERE forum=?", (forum,)):
            pid, seq = _int(pid), _int(seq)
            self.post[pid] = (tid, au, seq)
            if au:
                self.autorzy.add(au)
                self.autorzy_l[au.lower()].add(au)
                k = (tid, au)
                if tid is not None and seq is not None and (k not in self.pierwszy or seq < self.pierwszy[k]):
                    self.pierwszy[k] = seq

    def konto(self, nick):
        if nick in self.autorzy:
            return nick
        kand = self.autorzy_l.get(nick.lower(), set())
        return next(iter(kand)) if len(kand) == 1 else None

    def rozstrzygnij(self, pid_cytujacy, c):
        """Zwraca (cytowany autor | None, metoda, zgodność nicka z autorem postu z linku: True/False/None, ten sam wątek)."""
        tid, autor, seq = self.post.get(pid_cytujacy, (None, None, None))
        if c["pid"] is not None and c["pid"] in self.post:
            ctid, cau, _ = self.post[c["pid"]]
            zg = None if not c["nick"] else (c["nick"].lower() == (cau or "").lower())
            return cau, "post_id", zg, ctid == tid
        if c["nick"]:
            k = self.konto(c["nick"])
            if k is None:
                return None, "nick_brak", None, None
            p = self.pierwszy.get((tid, k))
            if p is not None and seq is not None and p < seq:
                return k, "nick_watek", None, True
            return k, "nick_forum", None, False
        return None, "anonim" if c["pid"] is None else "pid_brak", None, None


def main():
    cel = sys.argv[1]
    con = sqlite3.connect(os.path.join(cel, "azsecure.sqlite"))
    kat = os.path.join(cel, "grafy")
    os.makedirs(kat, exist_ok=True)
    raport, fora = [], {}
    with open(os.path.join(cel, "a7_cytaty.csv"), "w", encoding="utf-8", newline="") as fo:
        wr = csv.writer(fo)
        wr.writerow(["forum", "post_id", "thread_id", "autor", "cytowany", "cytowany_post_id", "nick_w_cytacie",
                     "regula", "kontener", "metoda", "zgodnosc_nicka", "ten_sam_watek"])
        biez, F, L, G = None, None, None, None

        def zamknij():
            if biez is None:
                return
            with open(os.path.join(kat, f"{biez}_eve_a.csv"), "w", encoding="utf-8", newline="") as fg:
                w = csv.writer(fg)
                w.writerow(["zrodlo", "cel", "waga"])
                w.writerows((u, v, n) for (u, v), n in sorted(G.items()))
            fora[biez] = (L, G)

        for forum, pid_raw, h in czytaj_zrzuty(cel):
            if forum != biez:
                zamknij()
                biez, F, L, G = forum, Forum(con, forum), collections.Counter(), collections.Counter()
                print(f"{forum}…", flush=True)
            L["postow"] += 1
            if not h:
                continue
            cs = cytaty_html(h)
            if cs is None:
                L["blad_parsera"] += 1
                continue
            if not cs:
                continue
            L["postow_z_cytatem"] += 1
            pid = _int(pid_raw)
            tid, autor, _ = F.post.get(pid, (None, None, None))
            for c in cs:
                if not c["gora"]:
                    L["cytat_zagniezdzony"] += 1
                    continue
                L["cytat"] += 1
                L["z_nickiem"] += c["nick"] is not None
                L["z_linkiem"] += c["pid"] is not None
                w, metoda, zg, watek = F.rozstrzygnij(pid, c)
                L["m_" + metoda] += 1
                if zg is not None:
                    L["kontrola_n"] += 1
                    L["kontrola_zgodne"] += zg
                if metoda == "post_id":
                    L["pid_ten_sam_watek"] += bool(watek)
                wr.writerow([forum, pid, tid, autor, w, c["pid"], c["nick"], c["regula"], c["kontener"], metoda,
                             "" if zg is None else int(zg), "" if watek is None else int(watek)])
                if w and autor and w != autor and metoda in ("post_id", "nick_watek"):
                    G[(autor, w)] += 1
                elif w and w == autor:
                    L["petla_wlasna"] += 1
        zamknij()

    for forum, (L, G) in fora.items():
        b = os.path.join(kat, f"{forum}_eve_b.csv")
        para_b, AB = set(), collections.Counter(G)
        if os.path.exists(b):
            with open(b, encoding="utf-8") as f:
                for r in csv.DictReader(f):
                    para_b.add(frozenset((r["zrodlo"], r["cel"])))
                    AB[(r["zrodlo"], r["cel"])] += int(r["waga"])
        # graf łączny (a)+(b) — obie formy odpowiedzi z DP[18] §4.2; waga = liczba cytatów + liczba odpowiedzi w wątku
        with open(os.path.join(kat, f"{forum}_eve_ab.csv"), "w", encoding="utf-8", newline="") as fg:
            w = csv.writer(fg)
            w.writerow(["zrodlo", "cel", "waga"])
            w.writerows((u, v, n) for (u, v), n in sorted(AB.items()))
        nowe = sum(1 for (u, v) in G if frozenset((u, v)) not in para_b)
        wez = {x for p in G for x in p}
        k_n = L["kontrola_n"]
        raport.append(
            f"\n===== {forum}: postów {L['postow']}; z cytatem {L['postow_z_cytatem']}; cytatów najwyższego poziomu "
            f"{L['cytat']} (zagnieżdżonych pominiętych {L['cytat_zagniezdzony']}); błędy parsera {L['blad_parsera']}\n"
            f"  z nickiem {L['z_nickiem']}, z linkiem do postu {L['z_linkiem']}\n"
            f"  metoda: post_id {L['m_post_id']} (ten sam wątek {L['pid_ten_sam_watek']}), nick_watek {L['m_nick_watek']}, "
            f"nick_forum (poza grafem) {L['m_nick_forum']}, nick bez konta {L['m_nick_brak']}, link do postu spoza zrzutu "
            f"{L['m_pid_brak']}, anonimowe {L['m_anonim']}; pętle własne {L['petla_wlasna']}\n"
            f"  kontrola: nick w cytacie = autor postu z linku: {L['kontrola_zgodne']}/{k_n}"
            + (f" ({100 * L['kontrola_zgodne'] / k_n:.1f}%)" if k_n else "") + "\n"
            f"  graf (a): krawędzi {len(G)}, suma wag {sum(G.values())}, węzłów {len(wez)}; par nieobecnych w grafie (b) "
            f"(bez kierunku) {nowe}" + (f" ({100 * nowe / len(G):.1f}%)" if G else "") + (" [brak grafu b]" if not para_b else ""))
    tekst = "".join(raport)
    with open(os.path.join(cel, "a7_cytaty.txt"), "w", encoding="utf-8") as f:
        f.write(tekst.lstrip() + "\n")
    print(tekst)


if __name__ == "__main__":
    main()
