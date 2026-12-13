"""Reply graph per forum according to Characterizing Eve (Pastrana et al., RAID 2018, section 4.2), variant (b):
edge V -> W when V replies in a thread started by W. Thread author = author of the post with the smallest post_seq (on a
tie - the smallest rowid). Weight = number of replies. No self-loops and no posts without an author.
Report (part 1): docs/feasibility_tests_2026-11.md §4.

Usage:
    python -I -X utf8 -m darkties.graphs.reply_graph data/azsecure/azsecure.sqlite data/azsecure/graphs \
        data/azsecure/reply_graph_report.txt NICK@FORUM [...]

Writes edge lists <forum>_eve_b.csv (source, target, weight) and a report. Forums without usable threads (exetools,
webkill) are skipped - profile: darkties.graphs.thread_profile.
"""

import csv
import os
import sqlite3
import sys
from collections import defaultdict

import networkx as nx

SKIP = {"exetools": "no thread_id", "webkill": "96% single-post threads"}
TRUNCATED = {
    "crackingfire",
    "hackhound",
    "antichat",
}  # jump in the number of threads at 20 posts (truncation check of the thread profile, part 1 §4)

FIRST_POST = (
    "SELECT p.thread_id, p.author, (SELECT COUNT(*) FROM posts q WHERE q.forum=p.forum "
    "AND q.thread_id=p.thread_id AND q.post_seq=p.post_seq) FROM posts p WHERE p.forum=? AND p.rowid = "
    "(SELECT r.rowid FROM posts r WHERE r.forum=p.forum AND r.thread_id=p.thread_id "
    "ORDER BY r.post_seq, r.rowid LIMIT 1)"
)
REPLIES = "SELECT thread_id, author FROM posts WHERE forum=? AND author IS NOT NULL AND author<>''"


def main():
    db, folder, out_path, candidates = sys.argv[1], sys.argv[2], sys.argv[3], sys.argv[4:]
    os.makedirs(folder, exist_ok=True)
    con = sqlite3.connect(db)
    cand = defaultdict(list)
    for k in candidates:
        nick, forum = k.rsplit("@", 1)
        cand[forum].append(nick)
    out = []
    for (forum,) in con.execute("SELECT DISTINCT forum FROM posts ORDER BY forum"):
        if forum in SKIP:
            out.append(f"\n===== {forum}: SKIPPED ({SKIP[forum]})")
            continue
        thread_author, ties = {}, 0
        for tid, author, n_min in con.execute(FIRST_POST, (forum,)):
            thread_author[tid] = author
            ties += n_min > 1
        G = nx.DiGraph()
        authors = set()
        for tid, author in con.execute(REPLIES, (forum,)):
            authors.add(author)
            w = thread_author.get(tid)
            if not w or w == author:
                continue
            if G.has_edge(author, w):
                G[author][w]["weight"] += 1
            else:
                G.add_edge(author, w, weight=1)
        with open(os.path.join(folder, f"{forum}_eve_b.csv"), "w", encoding="utf-8", newline="") as f:
            wr = csv.writer(f)
            wr.writerow(["source", "target", "weight"])
            wr.writerows((u, v, d["weight"]) for u, v, d in G.edges(data=True))
        n_aut, n_nodes = len(authors), G.number_of_nodes()
        wcc = max(nx.weakly_connected_components(G), key=len) if n_nodes else set()
        out.append(f"\n===== {forum}{'  [NOTE: threads truncated]' if forum in TRUNCATED else ''}")
        out.append(
            f"  authors {n_aut}; nodes with an edge {n_nodes}; isolated {n_aut - n_nodes} "
            f"({100 * (n_aut - n_nodes) / max(n_aut, 1):.1f}%)"
        )
        out.append(
            f"  edges {G.number_of_edges()}; sum of weights {sum(d['weight'] for *_, d in G.edges(data=True))}; "
            f"density {nx.density(G):.2e}; reciprocity {nx.reciprocity(G) if n_nodes else 0:.3f}"
        )
        out.append(
            f"  largest weakly connected component: {len(wcc)} ({100 * len(wcc) / max(n_nodes, 1):.1f}% of nodes); "
            f"threads with a post_seq tie at the start: {ties}"
        )
        if cand.get(forum):
            degs = sorted((G.in_degree(n) + G.out_degree(n) for n in G), reverse=True)
            low = {n.lower(): n for n in G}
            for nick in cand[forum]:
                n = low.get(nick.lower())
                if n is None:
                    out.append(f"  candidate {nick}: isolated or not in the graph")
                    continue
                deg = G.in_degree(n) + G.out_degree(n)
                pct = 100 * sum(1 for x in degs if x > deg) / len(degs)
                out.append(
                    f"  candidate {nick}: in {G.in_degree(n)}, out {G.out_degree(n)}, degree {deg} "
                    f"(top {pct:.1f}%), in the largest component: {n in wcc}"
                )
    text = "\n".join(out)
    open(out_path, "w", encoding="utf-8").write(text)
    print(text)


if __name__ == "__main__":
    main()
