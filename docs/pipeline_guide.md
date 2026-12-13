# Evaluating your own pipeline

For anyone who builds a ranking method — the agentic pipeline, a graph layer, a baseline — and wants it evaluated
under the [evaluation protocol](evaluation_protocol.md) next to the reference methods. The rules (what a method may
read, the metrics and the tests) are in the protocol §4–§7; this guide is the how-to. Setting up the data first:
[reproduction guide](reproduction.md) §1–§4.

Every method is evaluated on the **same folds**, generated once from the frozen labels. A method only has to write
**one ranking file per fold**:

```
labels ─► 1. folds (darkties evaluate folds) ─► 2. your method, once per fold ─► rankings/ ─► 3. darkties evaluate run
```

## 1. Generate the folds

Once, from the frozen labels, never after seeing results:

```
uv run darkties evaluate folds --labels data/seeds/seeds_v0.csv --groups data/seeds/labels_groups.csv --matches data/seeds/persona_matches.csv --population-graph <forum>=<reply graph csv> --out data/folds [--unit attck] [--schemes loo,block,curve,evidence,document,null]
```

`data/folds/manifest.json` lists the evaluation units (one group on one forum, by default) and the rejected units with
the reason. Each unit has:
- `folds.csv`: `fold_id, scheme, persona, role, block, seed_blocks`, with `role` ∈ `seed` | `test` | `excluded`;
- `folds_null.csv` (scheme `null`): null label sets for the full permutation test;
- `population.csv`: the candidate personas of the forum;
- `blocks.csv`: block (one actor) → personas, actor ids, tier, evidence type.

Personas are `forum:nick`, identical to the label tables.

## 2. Rank, once per fold

Read **only** the rows with `role = seed` of a fold and score the personas. Never read the test rows or the label
tables. A pipeline runs once per fold, not once per forum.

**Any language** — write `rankings/<method>/<unit>/<fold_id>.csv` with columns `persona,score`:
- higher score = more likely affiliated; one row per persona, no duplicates, finite scores;
- personas without a score may be omitted: they are ranked last, as one tie, so omitting personas gains nothing;
- a missing file for any evaluated fold is an error: a method cannot skip hard folds.

**A Python method on the forum graph** can instead plug into the ranking interface:
- `RankingMethod` (`src/darkties/ranking/base.py`): set `name` (and `needs_seeds = False` if the seeds are not used),
  implement `score(graph, seeds, rng_seed)` returning one float per graph node (`nan` = no score), add an instance with
  `register()`. `rank(graph, name, seeds, rng_seed)` then calls it like the reference methods and checks its output.
- `Graph(path, forum)` (`src/darkties/ranking/graph.py`) reads an edge list (`source,target`) as an undirected graph
  without weights and loops: `nodes` (persona ids), `idx`, sparse adjacency `A`, degrees `deg`, transition matrix `M`.
- Randomness only through `rng_seed` (`fold_seed(unit, fold_id)`), so reruns give identical files.
- A complete example that registers a method and writes its ranking files:
  [`src/darkties/ranking/README.md`](../src/darkties/ranking/README.md) ("Adding a method").

The reference methods (random, degree, shortest path, common neighbours, PPR α = 0.5 / 0.85, PPR/degree) write their
files the same way:

```
uv run darkties rank baselines --folds data/folds --graph <forum>=<reply graph csv> --out data/rankings [--methods ppr0.5,degree]
```

## 3. Evaluate

All methods at once; paired comparisons between them are included:

```
uv run darkties evaluate run --folds data/folds --rankings data/rankings --out result.json --graph <forum>=<reply graph csv> [--features features.csv] [--null-method ppr0.5] [--per-block per_actor.csv]
```

- `--graph` adds the strata (seed centrality, reachability, tie to a seed; protocol §7).
- `--features` (`persona,<numbers>`, e.g. post count and tenure) adds the matched-negative comparison.
- `--null-method` runs the full permutation test for a built-in method (needs the scheme `null` in step 1).
- `--per-block` writes values per actor id; keep that file local.

Where to read the result in `result.json` (aggregates only, no persona names), for method `M`:

| Key | Content |
|---|---|
| `methods.M.schemes.loo.descriptive` | R@10, R@50 (primary outcome), R@200, AUC, recall at false-alarm budgets |
| `methods.M.schemes.loo.conditional_test` | observed value, p-value and random mean per metric |
| `methods.M.schemes.loo.strata` | the same metrics per stratum (tier, seed centrality, reachability, tie to a seed) |
| `methods.M.confirmatory` | the confirmatory family (R@50, matched negatives) with Holm-adjusted p-values |
| `comparisons["loo|R@50"]` | every pair of methods: difference, two-sided p, Holm-adjusted p |

Other schemes (`block`, `curve`, `evidence`, `document`) have the same structure under `methods.M.schemes`; the curve
has `by_seed_count` instead of a test.

A single ranking can also be scored against a label file directly:
`uv run darkties evaluate metrics --labels … --ranking … --out …` (options at the top of
`src/darkties/evaluation/metrics.py`).
