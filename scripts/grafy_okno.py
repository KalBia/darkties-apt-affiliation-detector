"""Grafy odpowiedzi forum w oknie czasowym (DP 4.2 — graf interakcji; potrzebne do E3 — podział czasowy, E5 —
przenośność). Te same reguły co wersje pełne, więc bez okna wynik jest identyczny (test regresji w test_grafy_okno.py):
  (b) w12_graf.py — V -> W, gdy V odpowiada w wątku założonym przez W (Characterizing Eve, DP[18] §4.2, s. 7);
      autor wątku = autor postu o najmniejszym post_seq (remis — najmniejszy rowid), liczony ze WSZYSTKICH postów
      wątku, także sprzed okna;
  (a) a7_cytaty.py — V -> W, gdy V jawnie cytuje post W (metody post_id i nick_watek), z gotowego a7_cytaty.csv;
  (ab) suma wag (a) i (b).

Okno: krawędź jest zdarzeniem odpowiedzi/cytatu i ma datę postu odpowiadającego (cytującego) — do grafu wchodzą
zdarzenia z datą w [--od, --do] (daty ISO lub prefiksy: 2015, 2015-06, 2015-06-30; oba końce włącznie). Posty bez daty
przy ustawionym oknie są pomijane i liczone w raporcie. Wybór „data zdarzenia = data odpowiedzi, autor wątku z całej
historii” — [Predykcja] (odpowiedź w oknie na wątek założony wcześniej jest interakcją w oknie).

Użycie:
    python -I -X utf8 scripts/grafy_okno.py --baza dane/azsecure/azsecure.sqlite --cytaty dane/azsecure/a7_cytaty.csv \
        --kat dane/azsecure/grafy_okna/do_2015 [--od 2010] [--do 2015] [--fora antichat,rutor]

Zapisuje <kat>/<forum>_eve_b.csv, _eve_a.csv, _eve_ab.csv (zrodlo, cel, waga) i <kat>/raport.txt (parametry, liczby).
Bez treści postów.
"""
import argparse, collections, csv, os, pathlib, sqlite3, sys
import networkx as nx

POMIN_B = {"exetools": "brak thread_id", "webkill": "96% wątków jednopostowych"}  # jak w12_graf.py (POMIN)
KRAWEDZ_A = ("post_id", "nick_watek")  # jak a7_cytaty.py (graf główny)


def w_oknie(d, od, do):
    """d — data ISO albo None; od/do — prefiksy ISO albo None (brak ograniczenia)."""
    if od is None and do is None:
        return True
    if not d:
        return False
    return (od is None or od <= d[:len(od)]) and (do is None or d[:len(do)] <= do)


def _int(x):
    try:
        return int(x)
    except (TypeError, ValueError):
        return None


def graf_b(con, forum, od, do, L):
    autor_watku = {}
    for tid, autor in con.execute(
            "SELECT p.thread_id, p.author FROM posty p WHERE p.forum=? AND p.rowid = (SELECT r.rowid FROM posty r "
            "WHERE r.forum=p.forum AND r.thread_id=p.thread_id ORDER BY r.post_seq, r.rowid LIMIT 1)", (forum,)):
        autor_watku[tid] = autor
    G = nx.DiGraph()
    for tid, autor, d in con.execute(
            "SELECT p.thread_id, p.author, (SELECT data_iso FROM daty WHERE rid = p.rowid) FROM posty p "
            "WHERE p.forum=? AND p.author IS NOT NULL AND p.author<>''", (forum,)):
        L["b_postow"] += 1
        if not w_oknie(d, od, do):
            L["b_poza_oknem" if d else "b_bez_daty"] += 1
            continue
        L["b_autorzy"].add(autor)
        w = autor_watku.get(tid)
        if not w or w == autor:
            continue
        if G.has_edge(autor, w):
            G[autor][w]["waga"] += 1
        else:
            G.add_edge(autor, w, waga=1)
    return [(u, v, x["waga"]) for u, v, x in G.edges(data=True)]


def graf_a(con, wiersze, forum, od, do, L):
    data = {}
    if od is not None or do is not None:
        for pid, d in con.execute("SELECT p.post_id, (SELECT data_iso FROM daty WHERE rid = p.rowid) FROM posty p "
                                  "WHERE p.forum=?", (forum,)):
            data[_int(pid)] = d
    G = collections.Counter()
    for r in wiersze:
        if not (r["cytowany"] and r["autor"] and r["cytowany"] != r["autor"] and r["metoda"] in KRAWEDZ_A):
            continue
        L["a_cytatow"] += 1
        d = data.get(_int(r["post_id"])) if data else None
        if not w_oknie(d, od, do):
            L["a_poza_oknem" if d else "a_bez_daty"] += 1
            continue
        G[(r["autor"], r["cytowany"])] += 1
    return sorted(G.items())


def zapisz(sciezka, krawedzie):
    with open(sciezka, "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(["zrodlo", "cel", "waga"])
        w.writerows(krawedzie)


def uruchom(baza, cytaty, kat, od=None, do=None, fora=None):
    con = sqlite3.connect(pathlib.Path(baza).resolve().as_uri() + "?mode=ro", uri=True)
    os.makedirs(kat, exist_ok=True)
    po_forum = collections.defaultdict(list)
    for r in csv.DictReader(open(cytaty, encoding="utf-8")):
        po_forum[r["forum"]].append(r)
    wszystkie = [f for (f,) in con.execute("SELECT DISTINCT forum FROM posty ORDER BY forum")]
    raport = [f"okno: od {od or '—'} do {do or '—'} (włącznie, prefiksy ISO); baza {os.path.basename(baza)}; "
              f"cytaty {os.path.basename(cytaty)}"]
    for forum in (fora or wszystkie):
        if forum not in wszystkie:
            raise SystemExit(f"nieznane forum: {forum}")
        L = collections.Counter()
        L["b_autorzy"] = set()
        b = None
        if forum not in POMIN_B:
            b = graf_b(con, forum, od, do, L)
            zapisz(os.path.join(kat, f"{forum}_eve_b.csv"), b)
        a = graf_a(con, po_forum.get(forum, ()), forum, od, do, L)
        zapisz(os.path.join(kat, f"{forum}_eve_a.csv"), [(u, v, n) for (u, v), n in a])
        ab = collections.Counter(dict(a))
        for u, v, n in (b or ()):
            ab[(u, v)] += n
        zapisz(os.path.join(kat, f"{forum}_eve_ab.csv"), [(u, v, n) for (u, v), n in sorted(ab.items())])
        wez = {x for p in ab for x in p}
        raport.append(
            f"{forum}: " + (f"(b) pominięte ({POMIN_B[forum]})" if b is None else
                            f"(b) postów {L['b_postow']}, poza oknem {L['b_poza_oknem']}, bez daty {L['b_bez_daty']}, "
                            f"autorów w oknie {len(L['b_autorzy'])}, krawędzi {len(b)}")
            + f"; (a) cytatów w grafie pełnym {L['a_cytatow']}, poza oknem {L['a_poza_oknem']}, bez daty {L['a_bez_daty']}, "
              f"krawędzi {len(a)}; (ab) krawędzi {len(ab)}, węzłów {len(wez)}")
    con.close()
    tekst = "\n".join(raport)
    open(os.path.join(kat, "raport.txt"), "w", encoding="utf-8").write(tekst + "\n")
    return tekst


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--baza", required=True)
    ap.add_argument("--cytaty", required=True, help="a7_cytaty.csv z a7_cytaty.py")
    ap.add_argument("--kat", required=True, help="katalog wyjściowy (nie katalog grafów pełnych)")
    ap.add_argument("--od")
    ap.add_argument("--do")
    ap.add_argument("--fora", help="lista po przecinku; domyślnie wszystkie")
    a = ap.parse_args(argv)
    for x in (a.od, a.do):
        if x is not None and not (x[:4].isdigit() and len(x) in (4, 7, 10)):
            ap.error(f"data {x!r}: oczekiwano RRRR, RRRR-MM albo RRRR-MM-DD")
    print(uruchom(a.baza, a.cytaty, a.kat, a.od, a.do, a.fora.split(",") if a.fora else None))


if __name__ == "__main__":
    sys.exit(main())
