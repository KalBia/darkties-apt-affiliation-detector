# `ranking` — ranking methods

Step 2 of 3 of the evaluation protocol: a method gets the forum graph and the seed personas of one fold and scores
every persona (higher = more likely tied to the seeds' group). It never sees the test personas of the fold. Protocol:
[§5 (interface) and §8 (reference methods)](../../../docs/evaluation_protocol.md).

| Module | What it contains |
|---|---|
| `base.py` | `RankingMethod` (abstract class: `name`, `needs_seeds`, `score(graph, seeds, rng_seed)`), the registry `REGISTRY`, `register()` and `rank()`, which calls a registered method by name and checks its output |
| `graph.py` | `Graph(path, forum)`: an edge list read as an undirected graph without weights and loops — personas `forum:nick` (`nodes`, `idx`), sparse adjacency `A`, degrees `deg`, column-stochastic transition matrix `M`; `load_graphs()` for `--graph forum=path` arguments |
| `baselines.py` | the seven reference methods, registered on import, and the command `darkties rank baselines`, which writes their rankings for every fold |

## Reference methods

| Name | Score |
|---|---|
| `random` | random number from a generator seeded by the fold (repeatable) |
| `degree` | degree in the forum graph; does not use the seeds (reference point for "activity alone") |
| `shortest` | minus the number of steps to the nearest seed; unreachable personas get no score |
| `common` | number of length-2 paths from the seeds (common neighbours with the seeds, with multiplicity) |
| `ppr0.5`, `ppr0.85` | personalised PageRank from the seeds, α = probability of continuing the walk (as `alpha` in `networkx.pagerank`); `ppr0.5` is the main reference (decision 1) |
| `ppr0.85_deg` | PPR α = 0.85 divided by degree (sensitivity variant only) |

PPR runs by power iteration on the sparse matrix until the L1 change is below 1e-12; the mass of nodes without edges
returns to the seeds, as in `networkx.pagerank`, and `tests/test_folds_runner.py` checks the agreement with networkx.

```
uv run darkties rank baselines --folds data/folds --graph antichat=data/azsecure/graphs/antichat_eve_b.csv --out data/rankings [--methods ppr0.5,degree]
```

## Adding a method

A method written in Python on the same graph subclasses `RankingMethod` and is registered; `rank()` then calls it like
the reference methods. To evaluate it, write its rankings for every fold
(`rankings/<method>/<unit>/<fold_id>.csv`, columns `persona,score`); the runner (`darkties evaluate run`) evaluates
every method that has ranking files, next to the reference methods.

```python
import os

import numpy as np

from darkties.ranking.base import RankingMethod, rank, register
from darkties.ranking.baselines import fold_seed, read_folds, write_ranking
from darkties.ranking.graph import Graph


class SeedNeighbours(RankingMethod):
    """Number of seeds among the direct neighbours of a persona."""

    name = "seed_neighbours"

    def score(self, graph, seeds, rng_seed):
        x = np.zeros(len(graph.nodes))
        x[seeds] = 1.0
        return graph.A @ x


register(SeedNeighbours())

G = Graph("f1.csv", "f1")  # edge list of one forum
unit = "f1__G1"  # a unit from folds/manifest.json
out = f"rankings/seed_neighbours/{unit}"
os.makedirs(out, exist_ok=True)
for fold_id, fold in read_folds(f"folds/{unit}/folds.csv").items():
    seeds = [G.idx[p] for p in fold["seed"] if p in G.idx]  # only the seeds; never read fold["test"]
    write_ranking(f"{out}/{fold_id}.csv", G.nodes, rank(G, "seed_neighbours", seeds, fold_seed(unit, fold_id)))
```

`darkties rank baselines` and the full permutation test of the runner (`--null-method`) cover only the seven built-in
methods. A pipeline that is not a Python method on this graph (agents, other languages) only writes the ranking files.

## Rules

- `score` returns one finite number or `nan` per graph node (`nan` = no score, ranked after all scored personas);
  `rank()` rejects any other shape.
- Any randomness uses `rng_seed`, which `fold_seed()` derives from the unit and the fold, so reruns give identical
  files.
- A method must not read the test rows of a fold or the label tables.
