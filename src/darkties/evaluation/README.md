# `evaluation` — the evaluation protocol

The tools of the [evaluation protocol](../../../docs/evaluation_protocol.md), shared by E2b (main ranking test) and by
E3, E4a, E4b, E5 and E6. Every method is evaluated on the same folds, generated once from the locked labels.

```
labels + reviewed matches ─► folds.py ─► folds (seeds / test per fold)
                                              │
                         any method (ranking/ or a pipeline) ─► one ranking file per fold
                                              │
                                          runner.py ─► pooled metrics, tests, paired comparisons (JSON)
```

| Module | Command | What it does | Output |
|---|---|---|---|
| `folds.py` | `darkties evaluate folds` | step 1: builds the evaluation units (one group, or one ATT&CK group, or the whole positive class, on one forum; by default at least two actors with a credible persona) and splits each unit into folds: leave one actor out (`loo`), block cross-validation (`block`), seed-count curve (`curve`), cross-evidence (`evidence`), blocking by document (`document`) or by group (`group`), null sets for the full permutation test (`null`); validates before writing | `<out>/manifest.json` (parameters, input checksums, units and rejected units with the reason); per unit `folds.csv`, `folds_null.csv`, `population.csv`, `blocks.csv` |
| `metrics.py` | `darkties evaluate metrics` | scores a single ranking against a label file: P@k, AP, nDCG, AUC with tie averaging, permutation test, worst-case label noise, matched negatives with balance diagnostics, strata | JSON with aggregates only; a table on screen |
| `runner.py` | `darkties evaluate run` | step 3: reads the folds and the rankings of every method, computes R@k (R@50 primary), AUC and recall at a false-alarm budget per held-out persona, aggregates persona → actor → unit → overall, runs the conditional and the full permutation test, worst-case noise, the matched-negative test, paired comparisons between methods (sign flips, Holm) and the strata | JSON with aggregates only; `--per-block` values per actor (keep local) |

Parts used by the two steps (no command of their own; each documents its rules and sources at the top):

| Module | Used by | Contents |
|---|---|---|
| `label_blocks.py` | `folds.py` | which labels are positives (unit, tier, level, group type and category, match verdict); actor blocks of a forum |
| `fold_schemes.py` | `folds.py` | the split schemes of one unit and the validation of its folds |
| `fold_scores.py` | `runner.py` | metric values of a method in one fold (R@k, AUC, R@FPb) and the aggregation persona → actor → unit → overall |
| `permutation_tests.py` | `runner.py` | conditional and full permutation tests, worst-case noise, paired comparisons, the confirmatory family (Holm) |
| `matched_negatives.py` | `runner.py` | matched negatives: features, greedy matching, balance, permutation test |
| `strata.py` | `runner.py` | strata of every held-out persona (tier, seed centrality, reachability, tie to a seed) and the seed-count curve |

How to use them for your own pipeline: [pipeline guide](../../../docs/pipeline_guide.md). Rationale for every
choice (unit, split, metric, test, strata): protocol §1–§9; development and checks:
[feasibility tests part 2](../../../docs/feasibility_tests_2026-11_part2.md) (§2 metrics, §5–§8 folds and runner).

## Rules

- Folds are generated **once**, before any result is seen, and the same `--seed` always gives identical files;
  `manifest.json` records the checksums of the inputs and of every module of the generator (`code_sha256`).
- A block (one actor, or actors sharing a handle) is never seed and test in the same fold; in `loo` every block is
  tested exactly once. Labelled personas of other groups are removed from the population of a unit.
- A missing ranking file for any evaluated fold is an error: a method cannot skip hard folds. Personas without a
  score are ranked last as one tie, so omitting personas gains nothing.
- Outputs contain aggregates only. Per-actor values (`--per-block`) carry `actor_id`s and stay local.
- `tests/test_metrics.py` checks the metrics against brute force and scikit-learn; `tests/test_folds_runner.py` checks
  the generator, the reference methods and the runner on a synthetic world with a known answer.
