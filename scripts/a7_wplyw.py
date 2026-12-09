"""A7 krok 5: co wnosi wariant (a) grafu (cytaty) do wariantu (b) (odpowiedź w wątku założonym przez W) — Characterizing
Eve, DP[18] §4.2. Porównanie grafów <forum>_eve_b.csv i <forum>_eve_ab.csv (a7_cytaty.py).

Użycie:
    python -I -X utf8 scripts/a7_wplyw.py dane/azsecure/azsecure.sqlite dane/azsecure/grafy dane/ziarna/dopasowania_person.csv dane/azsecure/a7_wplyw.txt

Dla każdego forum z oboma grafami: węzły, pary (bez kierunku), odsetek autorów bez krawędzi, największa spójna
składowa. Dla person z dopasowania_person.csv (ocena wiarygodne | mozliwe): stopień (liczba sąsiadów) w b i ab,
więzi bezpośrednie i odległości (bez kierunku) między personami z tego samego forum. Tylko nicki i liczby.
"""
import csv, itertools, os, sqlite3, sys
from collections import defaultdict
import networkx as nx


def wczytaj(p):
    G = nx.Graph()
    with open(p, encoding="utf-8") as f:
        for r in csv.DictReader(f):
            if r["zrodlo"] != r["cel"]:
                G.add_edge(r["zrodlo"], r["cel"])
    return G


def main():
    db, kat, dop, wyj = sys.argv[1:5]
    con = sqlite3.connect(db)
    persony = defaultdict(list)
    with open(dop, encoding="utf-8") as f:
        for r in csv.DictReader(f):
            if r["ocena"] in ("wiarygodne", "mozliwe"):
                forum, nick = r["persona"].split(":", 1)
                persony[forum].append((nick, r["ocena"], r["aktor_id"] or r["nick"]))
    out = []
    for forum in sorted({n.rsplit("_eve_", 1)[0] for n in os.listdir(kat) if n.endswith("_eve_ab.csv")}):
        pb, pab = os.path.join(kat, f"{forum}_eve_b.csv"), os.path.join(kat, f"{forum}_eve_ab.csv")
        if not os.path.exists(pb):
            out.append(f"\n===== {forum}: brak grafu (b) — pominięte w porównaniu")
            continue
        B, AB = wczytaj(pb), wczytaj(pab)
        n_aut = con.execute("SELECT COUNT(DISTINCT author) FROM posty WHERE forum=? AND author IS NOT NULL AND author<>''",
                            (forum,)).fetchone()[0]
        lcc = lambda G: max((len(c) for c in nx.connected_components(G)), default=0)  # noqa: E731
        out.append(f"\n===== {forum}: autorów {n_aut}")
        for naz, G in (("b ", B), ("ab", AB)):
            out.append(f"  {naz}: węzłów {G.number_of_nodes()} (bez krawędzi {100 * (n_aut - G.number_of_nodes()) / max(n_aut, 1):.1f}% "
                       f"autorów); par {G.number_of_edges()}; średni stopień {2 * G.number_of_edges() / max(G.number_of_nodes(), 1):.2f}; "
                       f"największa składowa {lcc(G)}")
        out.append(f"  przyrost (ab względem b): węzłów +{AB.number_of_nodes() - B.number_of_nodes()}, "
                   f"par +{AB.number_of_edges() - B.number_of_edges()} "
                   f"(+{100 * (AB.number_of_edges() - B.number_of_edges()) / max(B.number_of_edges(), 1):.1f}%)")
        low = {n.lower(): n for n in AB}
        ps = []
        for nick, ocena, aktor in persony.get(forum, []):
            n = low.get(nick.lower())
            st_b = B.degree(n) if n in B else 0
            st_ab = AB.degree(n) if n in AB else 0
            out.append(f"  persona {nick} ({ocena}, {aktor}): sąsiadów b {st_b} -> ab {st_ab}" + ("" if n else " [brak w grafie]"))
            if n:
                ps.append((nick, n))
        for (n1, w1), (n2, w2) in itertools.combinations(ps, 2):
            d = {}
            for naz, G in (("b", B), ("ab", AB)):
                try:
                    d[naz] = nx.shortest_path_length(G, w1, w2) if (w1 in G and w2 in G) else None
                except nx.NetworkXNoPath:
                    d[naz] = None
            wsp = lambda G: len(set(G[w1]) & set(G[w2])) if (w1 in G and w2 in G) else 0  # noqa: E731
            out.append(f"  para {n1} – {n2}: odległość b {d['b']} -> ab {d['ab']}; wspólnych sąsiadów b {wsp(B)} -> ab {wsp(AB)}")
    tekst = "\n".join(out).lstrip()
    with open(wyj, "w", encoding="utf-8") as f:
        f.write(tekst + "\n")
    print(tekst)


if __name__ == "__main__":
    main()
