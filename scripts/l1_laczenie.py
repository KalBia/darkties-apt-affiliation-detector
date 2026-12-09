"""Moduł łączenia kont L1 v0 (A6.1, D18): pseudonimy z etykiet → konta (forum, autor) w AZSecure, z uzasadnieniem.

Użycie:
    python -I -X utf8 scripts/l1_laczenie.py --ziarna dane/ziarna/ziarna_v0.csv --baza dane/azsecure/azsecure.sqlite \
        --wyj dane/azsecure/l1_kandydaci.csv [--ograniczenia dane/ziarna/l1_ograniczenia.csv] [--rzad 3]

Wyjście: CSV par (ziarno, konto) + `<wyj bez .csv>_podsumowanie.txt`. Tylko nicki, liczby i metadane (daty, działy),
bez treści postów.

Klucze dopasowania (od najmocniejszego; para dostaje najmocniejszy typ, który pasuje):
  1 dokladne     — nick bez wielkości liter (jak W1.1);
  2 normalizacja — tylko litery łacińskie/cyrylickie i cyfry, ≥ 3 znaki (dokładnie normalizacja W1.1, więc wynik
                   typów 1–2 jest nadzbiorem W1.1 — sprawdza test regresji);
  3 homoglif     — NFKC + cyrylickie litery podobne do łacińskich → łacińskie;
  4 translit     — NFKC + transliteracja cyrylicy na łacinkę (tabela przybliżająca BGN/PCGN bez diakrytyków
                   [Predykcja]; nieformalne warianty, np. х → h zamiast kh, łapie tylko `edycja1`);
  5 leet         — 0→o 1→i 3→e 4→a 5→s 7→t @→a $→s przed transliteracją (gdy nick ma jakąś literę);
  6 bez_cyfr     — klucz translit bez cyfr na początku i końcu, reszta ≥ 4 znaki (dopisywanie cyfr do nicka jest
                   częste: Perito i in. 2011, s. 9);
  7 edycja1      — odległość Levenshteina 1 między kluczami translit, oba ≥ 6 znaków; kandydaci z indeksu
                   „symetrycznych usunięć” (zamiast porównań każdy z każdym; podobny pomysł dzielenia na grupy
                   kandydatów: Perito i in., s. 8), potem weryfikacja odległością;
  8 slug_uciety  — tylko fora ze slugiem (niżej): klucz translit pierwszego członu nicka ziarna (do pierwszej spacji,
                   kropki, myślnika albo znaku spoza ASCII), ≥ 4 znaki, = klucz translit zdekodowanego sluga konta.
                   Najsłabszy typ: pierwszy człon bywa pospolity, dlatego para jest zgłaszana TYLKO, gdy człon jest
                   rzadki (I(u) > log2 W, niżej) — inaczej każdy „Super …” pasowałby do konta „super” (decyzja
                   użytkownika 2026-12-09).

Fora, na których autor jest zapisany slugiem adresu profilu (FORA_SLUG: crackingarena, garage4hackers; vault gotchy
G21): klucze konta liczone z surowego sluga ORAZ z nicka po dekodowaniu (dekoduj_slug: „_25XX” = podwójnie
zakodowane %XX w UTF-8, resztki encji liczbowych „1075;” = &#1075;, encje nazwane „quot/amp/lt/gt” jako człony).
Pomiar na parach z A7 (nick w cytacie vs autor postu wskazanego linkiem, a7_cytaty.csv, 2026-12-09): niezgodności
wyjaśnione kluczem normalizacja/translit — crackingarena 5 → 13 ze 131 po dekodowaniu, garage4hackers 109 → 124
ze 154; ucięcie do pierwszego członu wyjaśnia kolejne 28 i 15. Reszta: konto sklejone z kilku osób, puste nazwy,
zmiany nicków — z samego nicka nieodzyskiwalne.

Pospolitość (siła dowodu tożsamości):
  - autorow_o_kluczu — ile par (forum, autor) w korpusie ma ten klucz (typ dopasowania pary; dla edycja1 klucz
    translit konta);
  - zaskoczenie_bity — I(u) = −log2 P(u) w znakowym łańcuchu Markowa rzędu n (n-gramy) wytrenowanym na kluczach
    translit wszystkich kont korpusu, z pominięciem samego u (leave-one-out) — metoda Perito i in. 2011, s. 3–4
    (oni: 5-gramy na 10 mln nicków; tu domyślnie trigramy, bo korpus ma ~79 tys. kont [Predykcja]; wygładzanie add-1
    [Predykcja], praca podaje tylko iloraz liczności);
  - p_unikalny = 1 / (P(u)·(W−1) + 1) — Perito i in., dodatek (s. 11); W = 1,93 mld (populacja internetu, jak
    w pracy, s. 11; parametr `--populacja`);
  - rzadki ⇔ I(u) > log2 W ≈ 30,8 bita (Perito i in., s. 3: „u identyfikuje jednoznacznie, gdy I(u) > log2 W”).
    Pomiar 2026-12-06: z W = liczba kont korpusu (79 038, próg 16,3) 99% nicków korpusu było „rzadkich”, bo model
    zaniża P(u) o 2–5 rzędów (tabela kalibracji w podsumowaniu); W z pracy daje próg w skali, w której autorzy
    raportują zaskoczenie (średnio > 35 bitów, s. 4). Zgodność skali naszego trigramowego modelu z ich 5-gramowym
    — [Predykcja]; wrażliwość: `--rzad 4/5`, `--populacja 79038`.

Metadane konta (bez treści): liczba postów, pierwsza i ostatnia data (daty.data_iso, daty.rid = posty.rowid), posty
bez daty, liczba działów, najczęstszy dział, odsetek postów przed datą publiczną etykiety.

Filtr niemożliwości czasowej (opcjonalny plik `aktor_id,od,do,zrodlo`; daty ISO lub ich prefiksy, np. 2019 lub
2019-05): wszystkie datowane posty konta w oknach aktora → `wykluczony`; część → flaga w kolumnie `w_oknie`.

Ocena wstępna (porządkuje kolejkę przeglądu metadanych A6.2, nie jest werdyktem) [Predykcja]:
  wykluczony — niemożliwe w czasie;
  silny  — typ 1–4, autorow_o_kluczu ≤ --maks-autorow (domyślnie 1), rzadki, klucz ≥ 5 znaków;
  sredni — typ 1–4 w pozostałych przypadkach albo typ 5–7 przy rzadkim kluczu;
  slaby  — reszta.

Miejsce na stylometrię (Konrad, E2a; D18): funkcja podobieństwa pary kont dopisywana jako kolejna kolumna oceny;
przy zbyt krótkiej historii — „za mało tekstu”.
"""
import argparse, csv, math, pathlib, re, sqlite3, sys, unicodedata, urllib.parse
from collections import Counter, defaultdict

TYPY = ["dokladne", "normalizacja", "homoglif", "translit", "leet", "bez_cyfr", "edycja1", "slug_uciety"]
BAZOWE = TYPY[:6]  # typy z bezpośredniego klucza (indeks); edycja1 i slug_uciety liczone osobno
RANGA = {t: i + 1 for i, t in enumerate(TYPY)}
MIN_DL = {"normalizacja": 3, "homoglif": 3, "translit": 3, "leet": 3, "bez_cyfr": 4}
MIN_DL_EDYCJA = 6
MIN_DL_SLUG = 4
FORA_SLUG = {"crackingarena", "garage4hackers"}  # autor = slug adresu profilu (gotchy G21; pomiar w opisie wyżej)
_SLUG_PCT = re.compile(r"_25(?=[0-9A-Fa-f]{2})")
_SLUG_ENC_LICZB = re.compile(r"(?<![0-9])(\d{2,5});")
_SLUG_ENC_NAZW = re.compile(r"(^|[-_])(quot|amp|lt|gt)(?=[-_]|$)")
_SLUG_SEP = re.compile(r"[\s.\-]|[^\x00-\x7f]")
W_PERITO = 1_930_000_000  # populacja internetu przyjęta przez Perito i in. 2011, dodatek (s. 11)

HOMOGLIFY = str.maketrans("аеорсухкмтнв", "aeopcyxkmthb")
TRANSLIT = {
    "а": "a", "б": "b", "в": "v", "г": "g", "д": "d", "е": "e", "ё": "e", "ж": "zh", "з": "z", "и": "i", "й": "y",
    "к": "k", "л": "l", "м": "m", "н": "n", "о": "o", "п": "p", "р": "r", "с": "s", "т": "t", "у": "u", "ф": "f",
    "х": "kh", "ц": "ts", "ч": "ch", "ш": "sh", "щ": "shch", "ъ": "", "ы": "y", "ь": "", "э": "e", "ю": "yu",
    "я": "ya", "і": "i", "ї": "yi", "є": "ye", "ґ": "g",
}
LEET = str.maketrans({"0": "o", "1": "i", "3": "e", "4": "a", "5": "s", "7": "t", "@": "a", "$": "s"})


def norm_w11(s):
    """Normalizacja z W1.1 (w11_dopasuj_ziarna.py) — bez zmian, żeby zachować regresję."""
    return re.sub(r"[^0-9a-zа-яё]", "", (s or "").lower())


def _nfkc(s):
    return unicodedata.normalize("NFKC", s or "").lower()


def klucz_translit(s):
    return re.sub(r"[^0-9a-z]", "", "".join(TRANSLIT.get(c, c) for c in _nfkc(s)))


def klucz_homoglif(s):
    return re.sub(r"[^0-9a-zа-яёіїєґ]", "", _nfkc(s).translate(HOMOGLIFY))


def klucz_leet(s):
    t = _nfkc(s)
    return klucz_translit(t.translate(LEET)) if any(c.isalpha() for c in t) else ""


def klucz_bez_cyfr(s):
    return klucz_translit(s).strip("0123456789")


FUNKCJE = {"normalizacja": norm_w11, "homoglif": klucz_homoglif, "translit": klucz_translit, "leet": klucz_leet,
           "bez_cyfr": klucz_bez_cyfr}


def dekoduj_slug(autor):
    """Nick odtworzony ze sluga adresu profilu (G21), np. 're3z_2540l' → 're3z@l', 'quot-vinnu-quot' → '-vinnu-'."""
    s = autor or ""
    if _SLUG_PCT.search(s):
        s = urllib.parse.unquote(_SLUG_PCT.sub("%", s), errors="replace")
    s = _SLUG_ENC_LICZB.sub(lambda m: chr(int(m.group(1))) if 32 <= int(m.group(1)) <= 0x10FFFF else m.group(0), s)
    return _SLUG_ENC_NAZW.sub(r"\1", s)


def klucz_pierwszy_czlon(nick):
    """Klucz translit części nicka przed pierwszym separatorem (spacja, kropka, myślnik, znak spoza ASCII); pusty, gdy
    nick nie ma separatora albo człon < MIN_DL_SLUG — wtedy ucięcie niczego nie zmienia albo dowód jest za słaby."""
    s = _nfkc(nick).strip()
    m = _SLUG_SEP.search(s)
    if not m:
        return ""
    k = klucz_translit(s[:m.start()])
    return k if len(k) >= MIN_DL_SLUG else ""


def klucze(nick):
    """Klucze typów 1–6 (pusty napis = typ nie dotyczy tego nicka)."""
    k = {"dokladne": (nick or "").strip().lower()}
    for typ, f in FUNKCJE.items():
        v = f(nick)
        k[typ] = v if len(v) >= MIN_DL[typ] else ""
    return k


def usuniecia(s):
    return {s[:i] + s[i + 1:] for i in range(len(s))}


def levenshtein(a, b):
    poprz = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        biez = [i]
        for j, cb in enumerate(b, 1):
            biez.append(min(poprz[j] + 1, biez[j - 1] + 1, poprz[j - 1] + (ca != cb)))
        poprz = biez
    return poprz[-1]


class ModelZnakowy:
    """Łańcuch Markowa na znakach rzędu n (n-gramy), add-1, z leave-one-out (Perito i in. 2011, s. 4)."""

    def __init__(self, klucze_treningowe, n=3):
        """klucze_treningowe: klucz każdego konta (z powtórzeniami — populacja to konta, więc nick używany przez
        wiele kont waży więcej) [Predykcja: Perito i in. trenują na liście nicków z kilku serwisów]."""
        self.n, self.ngr, self.ctx = n, Counter(), Counter()
        alfabet = set()
        self.liczn = Counter(klucze_treningowe)
        for k, c in self.liczn.items():
            for g in self._ngramy(k):
                self.ngr[g] += c
                self.ctx[g[:-1]] += c
            alfabet.update(k)
        self.V = len(alfabet) + 1  # + symbol końca

    def _ngramy(self, k):
        s = "^" * (self.n - 1) + k + "$"
        return [s[i:i + self.n] for i in range(len(s) - self.n + 1)]

    def bity(self, k, loo=True):
        """−log2 P(k); loo — bez jednego wystąpienia k w liczebnościach (Perito i in., s. 4)."""
        gr = self._ngramy(k)
        wl, wc = (Counter(gr), Counter(g[:-1] for g in gr)) if (loo and self.liczn[k]) else (Counter(), Counter())
        return sum(-math.log2((self.ngr[g] - wl[g] + 1) / (self.ctx[g[:-1]] - wc[g[:-1]] + self.V)) for g in gr)


class Indeks:
    def __init__(self, konta):
        """konta: lista par (forum, autor). Na forach FORA_SLUG klucze z surowego sluga i z nicka po dekodowaniu
        (para trafia do indeksu raz na klucz); kl_konta i dekod — postać zdekodowana."""
        self.idx = {t: defaultdict(list) for t in BAZOWE}
        self.slug = defaultdict(list)  # klucz translit zdekodowanego sluga → konta z FORA_SLUG (typ slug_uciety)
        self.kl_konta, self.dekod = {}, {}
        for para in konta:
            forum, autor = para
            postacie = [autor]
            if forum in FORA_SLUG:
                d = dekoduj_slug(autor)
                if d != autor:
                    self.dekod[para] = d
                    postacie.append(d)
            kks = [klucze(p) for p in postacie]
            self.kl_konta[para] = kks[-1]
            for t in BAZOWE:
                for v in dict.fromkeys(kk[t] for kk in kks):
                    if v:
                        self.idx[t][v].append(para)
            if forum in FORA_SLUG and kks[-1]["translit"]:
                self.slug[kks[-1]["translit"]].append(para)
        self.usun = defaultdict(set)
        for v in self.idx["translit"]:
            if len(v) >= MIN_DL_EDYCJA:
                self.usun[v].add(v)
                for w in usuniecia(v):
                    self.usun[w].add(v)

    def dopasuj(self, nick):
        """{(forum, autor): (typ, klucz, odleglosc)} — najmocniejszy typ dla każdej pary."""
        wynik = {}
        kk = klucze(nick)
        for t in BAZOWE:
            if kk[t]:
                for para in self.idx[t].get(kk[t], ()):
                    wynik.setdefault(para, (t, kk[t], 0))
        s = kk["translit"]
        if len(s) >= MIN_DL_EDYCJA:
            kand = set()
            for w in usuniecia(s) | {s}:
                kand |= self.usun.get(w, set())
            for c in sorted(kand):
                if c != s and levenshtein(s, c) == 1:
                    for para in self.idx["translit"][c]:
                        wynik.setdefault(para, ("edycja1", c, 1))
        p = klucz_pierwszy_czlon(nick)
        if p:
            for para in self.slug.get(p, ()):
                wynik.setdefault(para, ("slug_uciety", p, 0))
        return wynik


def wczytaj_ograniczenia(sciezka):
    okna = defaultdict(list)
    if sciezka:
        for r in csv.DictReader(open(sciezka, encoding="utf-8")):
            okna[r["aktor_id"]].append((r["od"].strip(), r["do"].strip(), r.get("zrodlo", "")))
    return okna


def w_oknie(d, od, do):
    return od <= d[:len(od)] and d[:len(do)] <= do


def metadane(con, forum, autor):
    wiersze = con.execute("SELECT p.subforum, d.data_iso FROM posty p LEFT JOIN daty d ON d.rid = p.rowid "
                          "WHERE p.forum = ? AND p.author = ?", (forum, autor)).fetchall()
    daty = sorted(d for _, d in wiersze if d)
    dzialy = Counter(s for s, _ in wiersze)
    return {"postow": len(wiersze), "daty": daty, "bez_daty": len(wiersze) - len(daty), "dzialow": len(dzialy),
            "najczestszy_dzial": dzialy.most_common(1)[0][0] if dzialy else ""}


def uruchom(ziarna_csv, baza, wyj, ograniczenia=None, rzad=3, populacja=None, maks_autorow=1, w11=None):
    con = sqlite3.connect(pathlib.Path(baza).resolve().as_uri() + "?mode=ro", uri=True)  # tylko do odczytu
    try:
        return _uruchom(con, ziarna_csv, wyj, ograniczenia, rzad, populacja, maks_autorow, w11)
    finally:
        con.close()


def _uruchom(con, ziarna_csv, wyj, ograniczenia, rzad, populacja, maks_autorow, w11):
    seeds = list(csv.DictReader(open(ziarna_csv, encoding="utf-8")))
    konta =[tuple(r) for r in con.execute("SELECT DISTINCT forum, author FROM posty "
                                            "WHERE author IS NOT NULL AND author <> ''")]
    ind = Indeks(konta)
    # jeden klucz na konto (na forach ze slugiem — postać zdekodowana), żeby konto nie liczyło się dwa razy
    model = ModelZnakowy([kk["translit"] for kk in ind.kl_konta.values() if kk["translit"]], n=rzad)
    W = populacja or W_PERITO
    prog = math.log2(W)
    okna = wczytaj_ograniczenia(ograniczenia)
    meta_cache, rows = {}, []
    for s in seeds:
        for para, (typ, klucz, odl) in sorted(ind.dopasuj(s["nick"]).items(), key=lambda x: (RANGA[x[1][0]], x[0])):
            forum, autor = para
            n_kl = len(ind.idx["translit" if typ in ("edycja1", "slug_uciety") else typ][klucz])
            # Model jest trenowany na kluczach translit kont. Zaskoczenie liczymy dla klucza, który jest dowodem:
            # typy 1–5 i edycja1 — klucz translit konta (z leave-one-out, bo jest w treningu); bez_cyfr — wspólny
            # rdzeń bez cyfr (bez leave-one-out, bo rdzeń nie musi być kluczem żadnego konta).
            kt = klucz if typ in ("edycja1", "bez_cyfr") else ind.kl_konta[para]["translit"]
            bity = model.bity(kt, loo=(typ != "bez_cyfr")) if kt else float("nan")
            dl = len(kt)
            p_u = 2.0 ** (-bity) if bity == bity else float("nan")
            p_uniq = 1.0 / (p_u * (W - 1) + 1) if p_u == p_u else float("nan")
            rzadki = bity == bity and bity > prog
            if typ == "slug_uciety" and not rzadki:
                continue  # decyzja użytkownika 2026-12-09: ucięty slug tylko przy rzadkim członie (np. „super” — nie)
            if para not in meta_cache:
                meta_cache[para] = metadane(con, forum, autor)
            m = meta_cache[para]
            pub = (s.get("data_publiczna") or "").strip()
            przed = (sum(d[:len(pub)] < pub for d in m["daty"]) / len(m["daty"])) if (pub and m["daty"]) else ""
            ok_aktora = okna.get(s.get("aktor_id", ""), ())
            w_okn = sum(any(w_oknie(d, od, do) for od, do, _ in ok_aktora) for d in m["daty"])
            zrodla_okien = [zr for od, do, zr in ok_aktora if any(w_oknie(d, od, do) for d in m["daty"])]
            wykl = bool(m["daty"]) and w_okn == len(m["daty"])
            powody = []
            if wykl:
                ocena = "wykluczony"
                powody.append(f"wszystkie datowane posty w oknie niemożliwości ({'; '.join(zrodla_okien)})")
            else:
                if RANGA[typ] <= 4:
                    warunki = [(n_kl <= maks_autorow, f"kont o kluczu {n_kl} > {maks_autorow}"),
                               (rzadki, f"zaskoczenie {bity:.1f} ≤ log2 W {prog:.1f}"),
                               (dl >= 5, f"klucz {dl} < 5 znaków")]
                    zle = [opis for ok, opis in warunki if not ok]
                    ocena = "silny" if not zle else "sredni"
                    powody += zle or ["typ 1–4, klucz unikalny i rzadki"]
                else:
                    ocena = "sredni" if rzadki else "slaby"
                    powody.append(f"typ {typ}, " + ("rzadki klucz" if rzadki else f"zaskoczenie {bity:.1f} ≤ log2 W {prog:.1f}"))
                if w_okn:
                    powody.append(f"{w_okn} postów w oknie niemożliwości")
            rows.append({
                "nick_ziarna": s["nick"], "aktor_id": s.get("aktor_id", ""), "grupa_id": s.get("grupa_id", ""),
                "grupa": s.get("grupa", ""), "typ_grupy": s.get("typ_grupy", ""), "tier": s.get("tier", ""),
                "data_publiczna": pub, "forum": forum, "autor": autor, "autor_dekod": ind.dekod.get(para, ""), "typ": typ, "klucz": klucz, "odleglosc": odl,
                "autorow_o_kluczu": n_kl, "zaskoczenie_bity": f"{bity:.2f}", "p_unikalny": f"{p_uniq:.4f}",
                "postow": m["postow"], "data_min": m["daty"][0] if m["daty"] else "",
                "data_max": m["daty"][-1] if m["daty"] else "", "postow_bez_daty": m["bez_daty"], "dzialow": m["dzialow"],
                "najczestszy_dzial": m["najczestszy_dzial"],
                "odsetek_przed_publiczna": f"{przed:.2f}" if przed != "" else "", "w_oknie": w_okn,
                "ocena": ocena, "powod": "; ".join(powody)})
    pola = list(rows[0]) if rows else ["brak"]
    with open(wyj, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=pola, lineterminator="\n")
        w.writeheader()
        w.writerows(rows)
    podsumowanie = podsumuj(rows, seeds, konta, model, W, prog, rzad, w11)
    sciezka_pods = re.sub(r"\.csv$", "", wyj) + "_podsumowanie.txt"
    open(sciezka_pods, "w", encoding="utf-8").write(podsumowanie + "\n")
    return rows, podsumowanie


def mediana(x):
    x = sorted(x)
    return x[len(x) // 2] if x else float("nan")


def podsumuj(rows, seeds, konta, model, W, prog, rzad, w11=None):
    bity = {k: model.bity(k) for k in model.liczn}
    zask = list(bity.values())
    L = [f"kont (forum, autor) w korpusie: {len(konta)}; kluczy translit: {len(model.liczn)}; ziaren: {len(seeds)}",
         f"model: n-gramy rzędu {rzad}, add-1, leave-one-out, trening na kontach (z krotnością); W = {W}; "
         f"próg rzadkości log2 W = {prog:.2f} bitów; mediana zaskoczenia kluczy korpusu {mediana(zask):.2f} bitów; "
         f"odsetek kluczy korpusu powyżej progu {sum(z > prog for z in zask) / max(len(zask), 1):.3f}",
         f"kalibracja (klucze według liczby kont m; „inne konta” = m − 1 rzeczywiście vs P(u)·(N−1) według modelu, "
         f"N = {len(konta)} kont korpusu; m zawyża ta sama osoba na kilku forach):"]
    for nazwa, lo, hi in (("m = 1", 1, 1), ("m = 2", 2, 2), ("m = 3–5", 3, 5), ("m ≥ 6", 6, 10 ** 9)):
        kk = [k for k, m in model.liczn.items() if lo <= m <= hi]
        if kk:
            L.append(f"  {nazwa:<8} kluczy {len(kk):>6}; mediana bitów {mediana([bity[k] for k in kk]):6.2f}; "
                     f"powyżej progu {sum(bity[k] > prog for k in kk) / len(kk):.3f}; mediana innych kont: rzeczywiście "
                     f"{mediana([model.liczn[k] - 1 for k in kk])}, według modelu "
                     f"{mediana([2 ** -bity[k] * (len(konta) - 1) for k in kk]):.2g}")
    L.append(f"par (ziarno, konto): {len(rows)}")
    L.append("pary według typu: " + ", ".join(f"{t} {sum(r['typ'] == t for r in rows)}" for t in TYPY))
    L.append("pary według oceny: " + ", ".join(f"{o} {sum(r['ocena'] == o for r in rows)}"
                                               for o in ("silny", "sredni", "slaby", "wykluczony")))
    z_traf = {r["nick_ziarna"] for r in rows}
    z_w11 = {r["nick_ziarna"] for r in rows if r["typ"] in ("dokladne", "normalizacja")}
    L.append(f"ziaren z ≥ 1 trafieniem: {len(z_traf)}/{len(seeds)}; tylko typami W1.1 (dokladne, normalizacja): "
             f"{len(z_w11)}; nowe (tylko typy 3–7): {len(z_traf - z_w11)}")
    for o in ("silny", "sredni"):
        L.append(f"ziaren z ≥ 1 parą „{o}”: {len({r['nick_ziarna'] for r in rows if r['ocena'] == o})}")
    L.append("\nwedług grupy (aktorów z parą silną / średnią / dowolną; forów z parą silną lub średnią):")
    po_gr = defaultdict(list)
    for r in rows:
        po_gr[r["grupa_id"]].append(r)
    for g in sorted(po_gr):
        rr = po_gr[g]
        akt = lambda oc: len({r["aktor_id"] for r in rr if r["ocena"] in oc})
        fora = {r["forum"] for r in rr if r["ocena"] in ("silny", "sredni")}
        L.append(f"  {g:<24} {akt(('silny',))} / {akt(('sredni',))} / {len({r['aktor_id'] for r in rr})}; "
                 f"fora: {len(fora)}")
    if w11:
        stare = list(csv.DictReader(open(w11, encoding="utf-8")))
        typy = {(r["nick_ziarna"], r["forum"], r["autor"]): r["typ"] for r in rows}
        brak = [r for r in stare if typy.get((r["nick_ziarna"], r["forum"], r["autor"])) != r["dopasowanie"]]
        L.append(f"\nregresja względem W1.1 ({w11}): wierszy W1.1 {len(stare)}; w L1 z tym samym typem "
                 f"{len(stare) - len(brak)}; rozbieżne {len(brak)}")
        L += [f"  rozbieżne: {r['nick_ziarna']} @ {r['forum']} / {r['autor']} ({r['dopasowanie']})" for r in brak]
    return "\n".join(L)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--ziarna", required=True)
    ap.add_argument("--baza", required=True)
    ap.add_argument("--wyj", required=True)
    ap.add_argument("--ograniczenia")
    ap.add_argument("--rzad", type=int, default=3, help="rząd n-gramów modelu znakowego (Perito i in.: 5)")
    ap.add_argument("--populacja", type=int, help="W we wzorach Perito i in.; domyślnie 1,93 mld jak w pracy (s. 11)")
    ap.add_argument("--maks-autorow", type=int, default=1)
    ap.add_argument("--w11", help="CSV z w11_dopasuj_ziarna.py do porównania para po parze (regresja)")
    a = ap.parse_args(argv)
    _, pods = uruchom(a.ziarna, a.baza, a.wyj, a.ograniczenia, a.rzad, a.populacja, a.maks_autorow, a.w11)
    print(pods)


if __name__ == "__main__":
    sys.exit(main())
