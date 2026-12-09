"""Generator podziałów etykiet na ziarna i test — protokół oceny v0 (docs/evaluation_protocol.md §3–5).

Krok 1 z 3: generator (ten skrypt, raz, przed wynikami) → metoda (rankingi_bazowe.py albo potok zespołu; dostaje tylko
ziarna) → runner (ocena_podzialow.py). Podziały zamraża się razem z protokołem v1 (manifest z sumami kontrolnymi).

WEJŚCIA
  --etykiety    ziarna_v0.csv z scripts/ziarna_buduj.py (zwalidowane etykiety: nick, aktor_id, grupa_id, poziom,
                tier, zrodlo, …). Aktor = jedna osoba ze źródła, bez nazwiska.
  --grupy       etykiety_grupy.csv (grupa_id, typ, attck, opcjonalnie kategoria). Kategoria (D15): `apt` — w klasie
                pozytywnej z poziomem z etykiety; `wspolpraca` — w klasie jako L2 (współpraca, DP 1.1), niezależnie od
                poziomu w etykiecie; `poza` — poza klasą (domyślnie pomijana, `--kategorie`). Brak kolumny = wszystkie
                grupy `apt` (zgodność wstecz).
  --dopasowania CSV `nick,persona,ocena[,aktor_id]` — dopasowanie pseudonimu z etykiet do konta na forum korpusu;
                persona = `forum:nick_na_forum`; ocena ∈ {wiarygodne, mozliwe, wykluczone} (przegląd metadanych b0,
                bez treści postów). Pusty aktor_id = wszyscy aktorzy z tym pseudonimem (wspólne nicki łączą aktorów).
  --populacja / --populacja-graf forum=lista_krawedzi.csv — persony forum (kandydaci). Persony z etykiet spoza
                populacji są do niej dopisywane (konto bez interakcji to nadal persona forum) i liczone w manifeście.

REGUŁY (protokół §3–4; źródła w docstringu runnera i w protokole)
  - Jednostka = forum × grupa (`--jednostka grupa_id`) albo forum × grupa ATT&CK (`--jednostka attck`; np. Conti
    i TrickBot = G0102) albo forum × cała klasa pozytywna (`--jednostka klasa` — „persony APT ogólnie”, A6.3;
    zmienia pytanie z „członkowie tej grupy” na „persony z dowolnej grupy klasy” [Predykcja: wymaga decyzji
    zespołu, zanim stanie się testem głównym]). Etykieta liczy się jako pozytyw, gdy tier ∈ --tiery, poziom
    (efektywny: L2 dla kategorii `wspolpraca`) ∈ --poziomy, typ grupy ∈ --typy, kategoria ∈ --kategorie.
  - Blok = składowa spójna grafu persona–aktor na jednym forum (wszystkie persony jednej osoby; wspólny nick łączy
    osoby). Blok należy do jednostki G, gdy KAŻDY jego aktor ma kwalifikującą się etykietę w G; gdy tylko część —
    blok niejednoznaczny, wyłączony (manifest). Jednostka wymaga ≥ --min-blokow bloków (Navlakha i Kingsford 2010:
    choroby z jednym genem nie dają się walidować).
  - Rola w podziale: seed | test | wylaczona. `wylaczona` = persona z etykietą (innej grupy, ocena „mozliwe” przy
    samych „wiarygodnych”, blok niejednoznaczny, blok nieużyty w krzywej) — ani ziarno, ani test, ani negatyw.
    Ocena „wykluczone” = to konto nie jest tą osobą → zwykła persona (może być negatywem).
  - Schematy:
      loo       pomiń jednego aktora (blok): jeden podział na blok (Navlakha i Kingsford 2010; blokowanie —
                Picart-Armada i in. 2019);
      blok      walidacja blokowa --cv-podzialy × --cv-powt (3 × 25, Picart-Armada i in. 2019), gdy bloków
                ≥ --blok-min [Predykcja: 10];
      krzywa    wynik vs liczba ziaren: dla każdego bloku testowego podzbiory 1 … m−2 pozostałych bloków
                (m−1 = loo), po --krzywa-losowan [Predykcja: 10] różnych losowań albo wszystkie, gdy jest ich mniej
                (Kloumann i Kleinberg 2014 — wynik zależy od liczby ziaren);
      dowod     ziarna = bloki z dokumentem sądowym (akt, skarga), test = bloki bez niego (Picart-Armada i in. 2019:
                inny typ dowodu); jeden podział, gdy obie strony niepuste;
      dokument  pomiń jeden „superblok”: bloki połączone wspólnym dokumentem (współoskarżeni) [Predykcja];
      grupa     pomiń jedną grupę: superbloki = bloki połączone wspólną grupą (aktor w dwóch grupach łączy je, żeby
                nie było przecieku); ziarna z pozostałych grup. Sens ma przy --jednostka klasa (przy grupa_id jest
                jeden superblok → 0 podziałów). Poza domyślnym zestawem schematów (opt-in);
      zerowe    zbiory zerowe do pełnego testu permutacyjnego: losowe persony bez etykiet o tej samej strukturze
                bloków, każdy zbiór przez całe loo (--zerowe powtórzeń) [Predykcja]; plik folds_zerowe.csv.

WYJŚCIE (--wyj KATALOG)
  manifest.json                       parametry, sumy sha256 wejść i skryptu, jednostki (także odrzucone z powodem)
  <jednostka>/folds.csv               fold_id, schemat, persona, rola, blok, ziaren_blokow
  <jednostka>/folds_zerowe.csv        to samo dla zbiorów zerowych (fold_id `zer0001_b01`)
  <jednostka>/population.csv          persona
  <jednostka>/bloki.csv               blok, persona, aktorzy, grupy, tier, dowod, dokumenty
Walidacja przed zapisem (blok nigdy nie jest jednocześnie ziarnem i testem; w loo każdy blok testem dokładnie raz);
błąd → kod 2, nic nie jest zapisywane. Ten sam --seed → identyczne pliki.

Użycie:
    python -I -X utf8 scripts/podzialy_buduj.py --etykiety dane/ziarna/ziarna_v0.csv
        --grupy dane/ziarna/etykiety_grupy.csv --dopasowania inputs/dopasowania_person.csv
        --populacja-graf antichat=dane/azsecure/grafy/antichat_eve_b.csv --wyj dane/podzialy [--jednostka attck]
"""
import argparse, csv, hashlib, itertools, json, math, os, re, sys
import numpy as np

SEED = 2026
OCENY = {"wiarygodne", "mozliwe", "wykluczone"}
KATEGORIE = {"apt", "wspolpraca", "poza"}
SCHEMATY_DOMYSLNE = ["loo", "blok", "krzywa", "dowod", "dokument", "zerowe"]
SCHEMATY = SCHEMATY_DOMYSLNE + ["grupa"]
POLA_FOLDS = ["fold_id", "schemat", "persona", "rola", "blok", "ziaren_blokow"]


class BladWalidacji(ValueError):
    pass


def blad(msg):
    print("BŁĄD:", msg, file=sys.stderr)
    sys.exit(2)


def sha256(sciezka):
    h = hashlib.sha256()
    with open(sciezka, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def czytaj_csv(sciezka, wymagane):
    with open(sciezka, encoding="utf-8-sig", newline="") as f:
        r = csv.DictReader(f)
        pola = r.fieldnames or []
        brak = [k for k in wymagane if k not in pola]
        if brak:
            blad(f"{sciezka}: brak kolumn {brak} (są: {pola})")
        return [{k: (v or "").strip() for k, v in w.items()} for w in r]


def forum_z(persona):
    if ":" not in persona or not persona.split(":", 1)[0] or not persona.split(":", 1)[1]:
        raise BladWalidacji(f"persona {persona!r} nie ma postaci forum:nick")
    return persona.split(":", 1)[0]


def typ_dowodu(zrodlo):
    """Typ dokumentu z kolumny zrodlo ziarna_v0.csv: sad (akt, skarga) | ofac | doj (komunikat) | inne."""
    z = zrodlo.lower()
    if z.startswith(("akt", "skarga")):
        return "sad"
    if "ofac" in z:
        return "ofac"
    if "doj" in z:
        return "doj"
    return "inne"


def dokument_id(zrodlo):
    """Dokument bez strony, paragrafu i kanału: „akt N.D.Ohio 2023 (TrickBot) par. 58 s. 12; Exploit” → „akt N.D.Ohio
    2023 (TrickBot)”."""
    d = zrodlo.split(";")[0]
    d = re.sub(r"\s+par\.\s*\d+.*$", "", d)
    d = re.sub(r"\s+s\.\s*\d+.*$", "", d)
    return d.strip()


def seed_jednostki(seed, nazwa):
    return int(hashlib.sha256(f"{seed}:{nazwa}".encode()).hexdigest()[:16], 16)


def skladowe(krawedzie, wezly):
    """Union-find: krawedzie = pary węzłów; zwraca listę zbiorów."""
    rodzic = {w: w for w in wezly}

    def korzen(x):
        while rodzic[x] != x:
            rodzic[x] = rodzic[rodzic[x]]
            x = rodzic[x]
        return x

    for a, b in krawedzie:
        ra, rb = korzen(a), korzen(b)
        if ra != rb:
            rodzic[rb] = ra
    grupy = {}
    for w in wezly:
        grupy.setdefault(korzen(w), set()).add(w)
    return list(grupy.values())


def waliduj(foldy, bloki_jednostki, schematy_loo=("loo",)):
    """foldy: lista wierszy POLA_FOLDS jednej jednostki. Podnosi BladWalidacji przy przecieku albo złej strukturze."""
    po_foldzie = {}
    for w in foldy:
        po_foldzie.setdefault(w["fold_id"], []).append(w)
    test_loo = {}
    for fid, ws in po_foldzie.items():
        role = {}
        for w in ws:
            if w["persona"] in role:
                raise BladWalidacji(f"{fid}: persona w dwóch wierszach (role {role[w['persona']]} i {w['rola']})")
            role[w["persona"]] = w["rola"]
        ziarna_b = {w["blok"] for w in ws if w["rola"] == "seed"}
        test_b = {w["blok"] for w in ws if w["rola"] == "test"}
        if not ziarna_b or not test_b:
            raise BladWalidacji(f"{fid}: brak ziaren albo testu")
        if ziarna_b & test_b:
            raise BladWalidacji(f"{fid}: blok {sorted(ziarna_b & test_b)} jednocześnie ziarnem i testem (przeciek)")
        if len({w["schemat"] for w in ws}) != 1:
            raise BladWalidacji(f"{fid}: wiele schematów w jednym podziale")
        if ws[0]["schemat"] in schematy_loo:
            for b in test_b:
                test_loo[b] = test_loo.get(b, 0) + 1
    if any(w["schemat"] in schematy_loo for w in foldy):
        zle = {b: test_loo.get(b, 0) for b in bloki_jednostki if test_loo.get(b, 0) != 1}
        if zle:
            raise BladWalidacji(f"loo: bloki nie są testem dokładnie raz: {zle}")


def wiersze_podzialu(fid, schemat, bloki, ziarna_b, test_b, wyl):
    out = []
    for b in sorted(ziarna_b):
        out += [dict(fold_id=fid, schemat=schemat, persona=p, rola="seed", blok=b, ziaren_blokow=len(ziarna_b))
                for p in sorted(bloki[b]["persony"])]
    for b in sorted(test_b):
        out += [dict(fold_id=fid, schemat=schemat, persona=p, rola="test", blok=b, ziaren_blokow=len(ziarna_b))
                for p in sorted(bloki[b]["persony"])]
    out += [dict(fold_id=fid, schemat=schemat, persona=p, rola="wylaczona", blok="", ziaren_blokow=len(ziarna_b))
            for p in sorted(wyl)]
    return out


def buduj_jednostke(bloki, wyl_staly, populacja_bez_etykiet, rng, a):
    """bloki: {blok_id: {persony, dowod, dokumenty, …}}; zwraca (folds, folds_zerowe, info)."""
    ids = sorted(bloki)
    m = len(ids)
    folds, info = [], {}
    sch = set(a.schematy)
    if "loo" in sch:
        for b in ids:
            folds += wiersze_podzialu(f"loo_{b}", "loo", bloki, set(ids) - {b}, {b}, wyl_staly)
        info["loo"] = m
    if "blok" in sch and m >= a.blok_min:
        n = 0
        for r in range(1, a.cv_powt + 1):
            kol = rng.permutation(m)
            for k, czesc in enumerate(np.array_split(kol, a.cv_podzialy), start=1):
                test_b = {ids[i] for i in czesc}
                folds += wiersze_podzialu(f"cv_r{r:02d}_f{k}", "blok", bloki, set(ids) - test_b, test_b, wyl_staly)
                n += 1
        info["blok"] = n
    if "krzywa" in sch and m >= 3:
        n = 0
        for b in ids:
            inne = [x for x in ids if x != b]
            for s in range(1, m - 1):
                wszystkie = math.comb(len(inne), s)
                if wszystkie <= a.krzywa_losowan:
                    wybory = [set(c) for c in itertools.combinations(inne, s)]
                else:
                    widziane, wybory = set(), []
                    while len(wybory) < a.krzywa_losowan:
                        c = tuple(sorted(rng.choice(len(inne), s, replace=False).tolist()))
                        if c not in widziane:
                            widziane.add(c)
                            wybory.append({inne[i] for i in c})
                for l, z in enumerate(wybory, start=1):
                    nieuzyte = set().union(*(bloki[x]["persony"] for x in inne if x not in z))
                    folds += wiersze_podzialu(f"krz_{b}_s{s}_l{l:02d}", "krzywa", bloki, z, {b},
                                              wyl_staly | nieuzyte)
                    n += 1
        info["krzywa"] = n
    if "dowod" in sch:
        sad = {b for b in ids if "sad" in bloki[b]["dowod"]}
        if sad and set(ids) - sad:
            folds += wiersze_podzialu("dowod", "dowod", bloki, sad, set(ids) - sad, wyl_staly)
            info["dowod"] = 1
        else:
            info["dowod"] = 0
    if "dokument" in sch:
        kraw = [(x, y) for x, y in itertools.combinations(ids, 2) if bloki[x]["dokumenty"] & bloki[y]["dokumenty"]]
        sup = sorted((sorted(s) for s in skladowe(kraw, ids)), key=lambda s: s[0])
        if len(sup) >= 2:
            for k, s in enumerate(sup, start=1):
                folds += wiersze_podzialu(f"dok_{k:02d}", "dokument", bloki, set(ids) - set(s), set(s), wyl_staly)
            info["dokument"] = len(sup)
        else:
            info["dokument"] = 0
    if "grupa" in sch:
        kraw = [(x, y) for x, y in itertools.combinations(ids, 2) if bloki[x]["grupy"] & bloki[y]["grupy"]]
        sup = sorted((sorted(s) for s in skladowe(kraw, ids)), key=lambda s: s[0])
        if len(sup) >= 2:
            for k, s in enumerate(sup, start=1):
                folds += wiersze_podzialu(f"grp_{k:02d}", "grupa", bloki, set(ids) - set(s), set(s), wyl_staly)
            info["grupa"] = len(sup)
        else:
            info["grupa"] = 0
    zerowe = []
    if "zerowe" in sch and a.zerowe > 0:
        rozm = [len(bloki[b]["persony"]) for b in ids]
        pula = sorted(populacja_bez_etykiet)
        if len(pula) < sum(rozm):
            raise BladWalidacji("za mało person bez etykiet na zbiory zerowe")
        wyl_z = wyl_staly | set().union(*(bloki[b]["persony"] for b in ids))
        for r in range(1, a.zerowe + 1):
            los = rng.choice(len(pula), sum(rozm), replace=False)
            zb, poz = {}, 0
            for b, n in zip(ids, rozm):
                zb[b] = {"persony": {pula[i] for i in los[poz:poz + n]}}
                poz += n
            for b in ids:
                zerowe += wiersze_podzialu(f"zer{r:04d}_{b}", "zerowe", zb, set(ids) - {b}, {b}, wyl_z)
        info["zerowe"] = a.zerowe
    return folds, zerowe, info


def zapisz_csv(sciezka, pola, wiersze):
    with open(sciezka, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=pola, lineterminator="\n")
        w.writeheader()
        w.writerows(wiersze)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--etykiety", required=True)
    ap.add_argument("--grupy", required=True)
    ap.add_argument("--dopasowania", required=True)
    ap.add_argument("--populacja", action="append", default=[])
    ap.add_argument("--populacja-graf", action="append", default=[])
    ap.add_argument("--wyj", required=True)
    ap.add_argument("--jednostka", choices=["grupa_id", "attck", "klasa"], default="grupa_id")
    ap.add_argument("--oceny", default="wiarygodne")
    ap.add_argument("--tiery", default="gold,silver")
    ap.add_argument("--poziomy", default="L3")
    ap.add_argument("--typy", default="finansowa,panstwowa,mieszana")
    ap.add_argument("--kategorie", default="apt,wspolpraca")
    ap.add_argument("--schematy", default=",".join(SCHEMATY_DOMYSLNE))
    ap.add_argument("--min-blokow", type=int, default=2)
    ap.add_argument("--blok-min", type=int, default=10)
    ap.add_argument("--cv-podzialy", type=int, default=3)
    ap.add_argument("--cv-powt", type=int, default=25)
    ap.add_argument("--krzywa-losowan", type=int, default=10)
    ap.add_argument("--zerowe", type=int, default=1000)
    ap.add_argument("--seed", type=int, default=SEED)
    a = ap.parse_args(argv)
    a.schematy = [s for s in a.schematy.split(",") if s]
    if set(a.schematy) - set(SCHEMATY):
        blad(f"nieznane schematy {sorted(set(a.schematy) - set(SCHEMATY))}")
    oceny_ok = set(a.oceny.split(","))
    if oceny_ok - (OCENY - {"wykluczone"}):
        blad("--oceny: dozwolone wiarygodne, mozliwe")
    tiery, poziomy, typy = set(a.tiery.split(",")), set(a.poziomy.split(",")), set(a.typy.split(","))
    kategorie = set(a.kategorie.split(","))
    if kategorie - KATEGORIE:
        blad(f"--kategorie: dozwolone {sorted(KATEGORIE)}")

    et = czytaj_csv(a.etykiety, ["nick", "aktor_id", "grupa_id", "poziom", "tier", "zrodlo"])
    grupy = {g["grupa_id"]: g for g in czytaj_csv(a.grupy, ["grupa_id", "typ", "attck"])}
    dop = czytaj_csv(a.dopasowania, ["nick", "persona", "ocena"])
    try:
        for g in grupy.values():
            g.setdefault("kategoria", "apt")  # brak kolumny = zgodność wstecz
            if g["kategoria"] not in KATEGORIE:
                raise BladWalidacji(f"grupy: {g['grupa_id']}: kategoria {g['kategoria']!r} spoza {sorted(KATEGORIE)}")
        for w in et:
            if w["grupa_id"] not in grupy:
                raise BladWalidacji(f"etykiety: nieznany grupa_id {w['grupa_id']!r}")
        if a.jednostka == "attck":
            klucz = lambda g: grupy[g]["attck"] or g
        elif a.jednostka == "klasa":
            klucz = lambda g: "klasa"
        else:
            klucz = lambda g: g

        def kwalifikuje(w):
            gr = grupy[w["grupa_id"]]
            poziom = "L2" if gr["kategoria"] == "wspolpraca" else w["poziom"]
            return (w["tier"] in tiery and poziom in poziomy and gr["typ"] in typy and gr["kategoria"] in kategorie)

        nick_akt, akt_gr, akt_et = {}, {}, {}
        for w in et:
            nick_akt.setdefault(w["nick"].lower(), set()).add(w["aktor_id"])
            akt_et.setdefault(w["aktor_id"], []).append(w)
            if kwalifikuje(w):
                akt_gr.setdefault(w["aktor_id"], set()).add(klucz(w["grupa_id"]))
        persona_akt, persona_ocena = {}, {}
        for i, w in enumerate(dop, start=2):
            if w["ocena"] not in OCENY:
                raise BladWalidacji(f"dopasowania w. {i}: ocena {w['ocena']!r} spoza {sorted(OCENY)}")
            forum_z(w["persona"])
            akt = nick_akt.get(w["nick"].lower())
            if not akt:
                raise BladWalidacji(f"dopasowania w. {i}: pseudonimu {w['nick']!r} nie ma w etykietach")
            if w.get("aktor_id"):
                if w["aktor_id"] not in akt:
                    raise BladWalidacji(f"dopasowania w. {i}: aktor {w['aktor_id']!r} nie ma pseudonimu {w['nick']!r}")
                akt = {w["aktor_id"]}
            p = w["persona"]
            if p in persona_ocena and persona_ocena[p] != w["ocena"]:
                raise BladWalidacji(f"dopasowania: persona {p!r} z dwiema różnymi ocenami")
            persona_ocena[p] = w["ocena"]
            persona_akt.setdefault(p, set()).update(akt)

        populacja = {}
        for s in a.populacja:
            for w in czytaj_csv(s, ["persona"]):
                populacja.setdefault(forum_z(w["persona"]), set()).add(w["persona"])
        wejscia = {os.path.basename(x): sha256(x) for x in [a.etykiety, a.grupy, a.dopasowania] + a.populacja}
        for s in a.populacja_graf:
            if "=" not in s:
                raise BladWalidacji(f"--populacja-graf {s!r}: oczekiwane forum=sciezka")
            forum, sc = s.split("=", 1)
            zb = populacja.setdefault(forum, set())
            for w in czytaj_csv(sc, ["zrodlo", "cel"]):
                zb.add(f"{forum}:{w['zrodlo']}")
                zb.add(f"{forum}:{w['cel']}")
            wejscia[os.path.basename(sc)] = sha256(sc)

        oznaczone = {}  # forum → persony z etykietą (wiarygodne + możliwe)
        for p, o in persona_ocena.items():
            if o != "wykluczone":
                oznaczone.setdefault(forum_z(p), set()).add(p)
        jednostki, odrzucone, pliki = {}, [], {}
        for forum in sorted(set(oznaczone) | set(populacja)):
            persony_ok = sorted(p for p in oznaczone.get(forum, ()) if persona_ocena[p] in oceny_ok)
            kraw = [(p, ("A", x)) for p in persony_ok for x in persona_akt[p]]
            wezly = set(persony_ok) | {("A", x) for p in persony_ok for x in persona_akt[p]}
            sklad = [s for s in skladowe(kraw, wezly)]
            gr_bloku = []
            for s in sklad:
                pers = {x for x in s if isinstance(x, str)}
                akt = {x[1] for x in s if isinstance(x, tuple)}
                gr_bloku.append((pers, akt))
            wszystkie_g = sorted({g for _, akt in gr_bloku for x in akt for g in akt_gr.get(x, ())})
            dodane = set(oznaczone.get(forum, ())) - populacja.get(forum, set())
            pop = populacja.get(forum, set()) | set(oznaczone.get(forum, ()))
            for g in wszystkie_g:
                nazwa = f"{forum}__{g}"
                bloki, niejedn = {}, []
                for pers, akt in sorted(gr_bloku, key=lambda t: min(t[0])):
                    maja = {x for x in akt if g in akt_gr.get(x, ())}
                    if not maja:
                        continue
                    if maja != akt:
                        niejedn.append(sorted(akt))
                        continue
                    wiersze = [w for x in akt for w in akt_et[x]]
                    bloki[f"b{len(bloki) + 1:02d}"] = {
                        "persony": pers, "aktorzy": sorted(akt),
                        "grupy": {w["grupa_id"] for w in wiersze if kwalifikuje(w) and klucz(w["grupa_id"]) == g},
                        "tier": "gold" if any(w["tier"] == "gold" for w in wiersze) else "silver",
                        "dowod": {typ_dowodu(w["zrodlo"]) for w in wiersze},
                        "dokumenty": {dokument_id(w["zrodlo"]) for w in wiersze}}
                if len(bloki) < a.min_blokow:
                    odrzucone.append({"jednostka": nazwa, "powod": f"bloków {len(bloki)} < {a.min_blokow}",
                                      "bloki_niejednoznaczne": niejedn,
                                      "grupy_blokow": sorted(set().union(set(), *(b["grupy"] for b in bloki.values())))})
                    continue
                uzyte = set().union(*(b["persony"] for b in bloki.values()))
                wyl = set(oznaczone.get(forum, ())) - uzyte
                rng = np.random.default_rng(seed_jednostki(a.seed, nazwa))
                folds, zerowe, info = buduj_jednostke(bloki, wyl, pop - set(oznaczone.get(forum, ())), rng, a)
                waliduj(folds, list(bloki))
                powt = {}
                for w in zerowe:  # każde powtórzenie zerowe to pełne loo — walidowane osobno
                    powt.setdefault(w["fold_id"].split("_")[0], []).append(w)
                for ws in powt.values():
                    waliduj(ws, list(bloki), schematy_loo=("zerowe",))
                jednostki[nazwa] = {"forum": forum, "grupa": g, "bloki": len(bloki),
                                    "grupy_blokow": sorted(set().union(*(b["grupy"] for b in bloki.values()))),
                                    "persony_pozytywne": len(uzyte), "wylaczone": len(wyl),
                                    "populacja": len(pop), "dopisane_do_populacji": len(dodane & pop),
                                    "bloki_niejednoznaczne": niejedn, "podzialy": info}
                pliki[nazwa] = (folds, zerowe, sorted(pop), bloki)
    except BladWalidacji as e:
        blad(str(e))

    os.makedirs(a.wyj, exist_ok=True)
    for nazwa, (folds, zerowe, pop, bloki) in pliki.items():
        kat = os.path.join(a.wyj, nazwa)
        os.makedirs(kat, exist_ok=True)
        zapisz_csv(os.path.join(kat, "folds.csv"), POLA_FOLDS, folds)
        if zerowe:
            zapisz_csv(os.path.join(kat, "folds_zerowe.csv"), POLA_FOLDS, zerowe)
        zapisz_csv(os.path.join(kat, "population.csv"), ["persona"], [{"persona": p} for p in pop])
        zapisz_csv(os.path.join(kat, "bloki.csv"),
                   ["blok", "persona", "aktorzy", "grupy", "tier", "dowod", "dokumenty"],
                   [{"blok": b, "persona": p, "aktorzy": "|".join(v["aktorzy"]), "grupy": "|".join(sorted(v["grupy"])),
                     "tier": v["tier"],
                     "dowod": "|".join(sorted(v["dowod"])), "dokumenty": "|".join(sorted(v["dokumenty"]))}
                    for b, v in sorted(bloki.items()) for p in sorted(v["persony"])])
        for f in ["folds.csv", "population.csv", "bloki.csv"] + (["folds_zerowe.csv"] if zerowe else []):
            jednostki[nazwa].setdefault("sha256", {})[f] = sha256(os.path.join(kat, f))
    manifest = {"parametry": {k: v for k, v in vars(a).items() if k not in ("wyj",)},
                "wejscia_sha256": wejscia,
                "skrypt_sha256": sha256(os.path.abspath(__file__)),
                "jednostki": jednostki, "odrzucone": odrzucone}
    with open(os.path.join(a.wyj, "manifest.json"), "w", encoding="utf-8") as f:
        json.dump(manifest, f, ensure_ascii=False, indent=1, sort_keys=True)
    print(f"jednostki: {len(jednostki)}; odrzucone: {len(odrzucone)}")
    for n, j in sorted(jednostki.items()):
        print(f"  {n}: bloków {j['bloki']}, person pozytywnych {j['persony_pozytywne']}, populacja {j['populacja']},"
              f" grupy {j['grupy_blokow']}, podziały {j['podzialy']}")
    for o in odrzucone:
        print(f"  odrzucona {o['jednostka']}: {o['powod']}" +
              (f"; grupy {o['grupy_blokow']}" if o["grupy_blokow"] else "") +
              (f"; niejednoznaczne {o['bloki_niejednoznaczne']}" if o["bloki_niejednoznaczne"] else ""))
    return 0


if __name__ == "__main__":
    sys.exit(main())
