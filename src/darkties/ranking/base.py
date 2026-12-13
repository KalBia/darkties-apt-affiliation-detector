"""Interface of a ranking method and the registry of methods — evaluation protocol v0 §8 (step 2 of 3: method).

A method gets the forum graph and the seed personas of one fold and returns a score for every graph node: higher =
ranked earlier (more likely tied to the seeds' group); np.nan = no score (ranked after every scored persona). It never
sees the test rows of the fold. A new method on the same graph subclasses RankingMethod and is added with register();
rank() then calls it by name like the built-in methods, which are registered when darkties.ranking.baselines is
imported. To be evaluated, a method writes one ranking file per fold (read_folds, write_ranking and fold_seed in
darkties.ranking.baselines; example in src/darkties/ranking/README.md); the fold runner (darkties.evaluation.runner)
evaluates every method that has ranking files. The reference-ranking command and the runner's full permutation test
(--null-method) cover only the built-in methods.
"""

from abc import ABC, abstractmethod

import numpy as np


class RankingMethod(ABC):
    """One ranking method. Subclasses set `name` (unique in the registry) and implement score()."""

    name: str = ""
    needs_seeds: bool = True  # False: the score does not use the seeds (random, degree) and is given without seeds

    @abstractmethod
    def score(self, graph, seeds, rng_seed):
        """graph: darkties.ranking.graph.Graph; seeds: non-empty list of node indices (may be empty only when
        needs_seeds is False); rng_seed: int for any randomness (derived from the fold — repeatable).
        Returns a float vector of length len(graph.nodes)."""


REGISTRY: dict[str, RankingMethod] = {}


def register(method):
    """Add an instance to REGISTRY under method.name; a second method under the same name is an error."""
    if not isinstance(method, RankingMethod):
        raise TypeError(f"{method!r} is not a RankingMethod")
    if not method.name:
        raise ValueError(f"{type(method).__name__}: empty name")
    if method.name in REGISTRY:
        raise ValueError(f"method {method.name!r} is already registered")
    REGISTRY[method.name] = method
    return method


def rank(graph, method, seeds, rng_seed):
    """Scores of the registered method `method` (name). seeds: graph node indices. Without seeds a method that needs
    them gives no score for any node. Returns a vector of length n (np.nan = no score)."""
    m = REGISTRY.get(method)
    if m is None:
        raise ValueError(f"unknown method {method!r} (registered: {sorted(REGISTRY)})")
    n = len(graph.nodes)
    if m.needs_seeds and not len(seeds):
        return np.full(n, np.nan)
    s = np.asarray(m.score(graph, seeds, rng_seed), dtype=float)
    if s.shape != (n,):
        raise ValueError(f"method {method!r} returned shape {s.shape}, expected ({n},)")
    return s
