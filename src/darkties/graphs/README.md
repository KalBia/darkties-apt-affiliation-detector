# `graphs` — interaction graphs

Persona interaction graphs of the forums, built with the method of Pastrana et al., *Characterizing Eve* (RAID 2018,
§4.2; reference [18] of the design proposal), and the tie graph of the Conti group used by E6. Every graph is an edge
list `source,target,weight` with forum nicks as nodes; the ranking code reads it as `forum:nick` personas
([`ranking/graph.py`](../ranking/graph.py)).

| Variant | Edge V → W when | File |
|---|---|---|
| (b) reply | V posts in a thread started by W; thread author = author of the first post (smallest `post_seq`, then smallest rowid) | `<forum>_eve_b.csv` |
| (a) quote | V explicitly quotes a post of W (top-level quotes only) | `<forum>_eve_a.csv` |
| (ab) union | sum of the weights of (a) and (b) | `<forum>_eve_ab.csv` |

| Module | Command | What it does | Output (in the data directory) |
|---|---|---|---|
| `thread_profile.py` | `darkties graphs thread-profile` | structure profile per forum: missing thread ids, authors and positions, posts per thread, single-post threads, duplicate positions, date-format patterns; no post content | `azsecure/thread_profile.txt` |
| `reply_graph.py` | `darkties graphs reply` | variant (b) for every forum with a usable thread structure (ExeTools and Webkill are skipped), plus statistics of the listed candidate personas | `azsecure/graphs/<forum>_eve_b.csv`, `azsecure/reply_graph_report.txt` |
| `quote_structure.py` | `darkties graphs quote-structure` | probe of the quote markup in the HTML of each forum (which forum engine, which container), used to write the parser | `azsecure/quote_structure.txt` |
| `quote_graph.py` | `darkties graphs quotes` | variant (a): parses the quotes of six forum engines (XenForo, vBulletin 3 and 4, phpBB, FluxBB/punBB, SMF), resolves the quoted author from the post link or from the nick of an earlier poster in the same thread; then the union (ab) | `azsecure/quotes.csv`, `azsecure/quote_graph_report.txt`, `azsecure/graphs/<forum>_eve_{a,ab}.csv` |
| `time_windows.py` | `darkties graphs time-windows` | the same three variants restricted to a date window (`--from`, `--to`); an edge is dated by the replying or quoting post, the thread starter comes from the whole history; without a window the output equals the full graphs byte for byte | `<dir>/<forum>_eve_{b,a,ab}.csv`, `<dir>/report.txt` |
| `conti_graph.py` | `darkties graphs conti` | rebuilds the Conti communication graph from the leaked logs as in Manatova, McGrath and Camp (J. Cybersecurity 2026) and checks every stage against the paper; cohesion of the group; position of the pseudonyms named by DOJ | `conti/conti_edges.csv`, `conti/conti_structure.txt` |

Method and results: [feasibility tests part 1 §4 and §6](../../../docs/feasibility_tests_2026-11.md) (reply graphs,
Conti graph), [part 3 §5 and §7](../../../docs/feasibility_tests_2026-12.md) (quote graph, time windows).

## Rules

- The graph variant used in the final evaluation is fixed in protocol v1 (protocol §2). The 34 AZSecure graph files
  and `quotes.csv` have checksums in `expected/derived.json`, and `verify` fails if they change.
- `tests/test_time_windows.py` checks the time-window tool against the full graphs (synthetic data in the unit tests;
  the real data with `--azsecure-dir`).
- Only identifiers, nicks and counts are written or printed. The Conti module uses message text only for internal
  comparisons (echoed messages, encrypted messages) and never prints it.
