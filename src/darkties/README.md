# The `darkties` package

Code of the data pipeline, the reference ranking methods, the evaluation protocol and the feasibility experiments.
The agentic pipeline described in the [design proposal](../../docs/design_proposal.pdf) is not here yet; it connects to
the evaluation by writing one ranking file per fold ([reproduction guide §7](../../docs/reproduction.md)).

| Package | Purpose | `darkties` group |
|---|---|---|
| [`acquisition/`](acquisition/README.md) | download the raw data; archives and documents checked by SHA-256 and stored read-only | `acquire` |
| [`corpus/`](corpus/README.md) | one SQLite database with all AZSecure forum posts; normalised post dates | `corpus` |
| [`labels/`](labels/README.md) | seed list from the label tables, alias → forum account candidates, contact identifiers, forum names in official documents | `labels` |
| [`graphs/`](graphs/README.md) | forum interaction graphs (reply, quote, union, time windows) and the Conti tie graph | `graphs` |
| [`ranking/`](ranking/README.md) | ranking-method interface and registry, forum graph for the methods, reference methods | `rank` |
| [`evaluation/`](evaluation/README.md) | evaluation protocol: fold generator, metrics, fold runner | `evaluate` |
| [`experiments/`](experiments/README.md) | semi-synthetic injection tests, quote-graph impact, E6 (`e6/`) | `experiments` |
| `common/` | shared helpers: download with retries (`download.py`), checksum and error exit (`io.py`), Holm adjustment (`stats.py`) | — |
| `cli.py` | the `darkties` command: one command per module, grouped as above | — |
| `reproduce.py` | reproduction driver: runs every step in order and checks the results against `expected/` | `reproduce` |
| `expected.py` | writes `expected/derived.json`: the label lock (`--labels-only`, after a label change) or all published checksums and key numbers from a full run | `expected` |

## Pipeline

```
acquire ─► corpus ─► labels ─────────────┐
                 └─► graphs ─► rank ─► evaluate
acquire (Conti) ─► graphs (Conti) ─► experiments (E6: Conti structure injected into a forum graph)
```

1. `acquire` downloads AZSecure (Wayback Machine), the Conti leak, DOJ press releases and indictments, and the OFAC
   list into the data directory.
2. `corpus build` turns the AZSecure dumps into `azsecure.sqlite`; `corpus dates` normalises the post dates.
3. `labels seeds` validates the label tables in `inputs/` and writes the seed list; `labels link-accounts` lists
   candidate forum accounts for every alias, to be reviewed by hand (outcomes go to `inputs/persona_matches.csv`).
4. `graphs reply` / `graphs quotes` / `graphs time-windows` build the forum interaction graphs.
5. `evaluate folds` splits the labels into seeds and test per fold; `rank baselines` (or any pipeline) writes one
   ranking per fold; `evaluate run` scores all methods on the same folds.

`uv run darkties reproduce --dry-run` prints every step with its exact command, in this order.

## Interfaces for new code

- **Ranking method** (`ranking/base.py`): subclass `RankingMethod`, set `name` (and `needs_seeds = False` if the
  seeds are not used), implement `score(graph, seeds, rng_seed)` returning one float per graph node (higher = ranked
  earlier, `nan` = no score), add an instance with `register()`. `rank(graph, name, seeds, rng_seed)` then calls it like
  the reference methods. A method sees only the seeds of a fold, never its test rows.
- **Forum graph** (`ranking/graph.py`): `Graph(path, forum)` reads an edge list (`source,target`) into an undirected
  graph without weights and loops: `nodes` (persona ids `forum:nick`), `idx`, sparse adjacency `A`, degrees `deg`,
  transition matrix `M`.
- **Ranking file** (any pipeline, any language): `rankings/<method>/<unit>/<fold_id>.csv` with columns
  `persona,score`; format and rules in [evaluation protocol §5](../../docs/evaluation_protocol.md).

## Conventions of the modules

- Every runnable module has a `main()` and documents its usage at the top of the file. It runs as
  `uv run python -I -X utf8 -m darkties.<package>.<module>` or through `darkties <group> <command>`, which starts the
  same module with the same interpreter flags. `-I` (isolated mode) keeps a downloaded file from shadowing a Python
  module. A new runnable module needs an entry in `COMMANDS` of `cli.py`; `tests/test_cli.py` fails otherwise.
- Modules print and write only handles, identifiers, dates and counts, never the content of forum posts or chats.
- Every source of randomness has a fixed seed, so a rerun (also in parallel, `reproduce --jobs`) gives identical files.
- Dependencies are pinned exactly in `pyproject.toml`: the checksums in `expected/` depend on the library versions.
- Data locations come from the command line (`reproduce --data-dir`), never from paths written into a module.
