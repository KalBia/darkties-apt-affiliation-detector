"""Tests of the ranking-method interface and registry (darkties.ranking.base) and of the built-in registration
(darkties.ranking.baselines). The numerics of the built-in methods are tested in tests/test_folds_runner.py
(test_baselines: agreement with networkx). Run:
    uv run pytest tests/test_ranking.py
"""

import numpy as np
import pytest

from darkties.ranking import base
from darkties.ranking.baselines import BUILTIN, METHODS
from darkties.ranking.graph import Graph


@pytest.fixture
def graph(tmp_path):
    # path a - b - c plus an isolated pair d - e
    p = tmp_path / "g.csv"
    p.write_text("source,target\na,b\nb,c\nd,e\na,a\n", encoding="utf-8")
    return Graph(p, "f")


@pytest.fixture
def registry(monkeypatch):
    """A copy of the registry for the test: registrations do not leak into other tests."""
    monkeypatch.setattr(base, "REGISTRY", dict(base.REGISTRY))
    return base.REGISTRY


class Constant(base.RankingMethod):
    name = "constant"

    def __init__(self, value=1.0, length=None):
        self.value, self.length, self.calls = value, length, 0

    def score(self, graph, seeds, rng_seed):
        self.calls += 1
        return np.full(self.length or len(graph.nodes), self.value)


def test_builtin_methods_registered_in_report_order():
    assert METHODS == ["random", "degree", "shortest", "common", "ppr0.5", "ppr0.85", "ppr0.85_deg"]
    assert all(base.REGISTRY[m.name] is m for m in BUILTIN)


def test_graph_without_loops(graph):
    assert graph.nodes == ["f:a", "f:b", "f:c", "f:d", "f:e"]
    assert graph.deg.tolist() == [1.0, 2.0, 1.0, 1.0, 1.0]


def test_new_method_through_rank(graph, registry):
    m = base.register(Constant(0.25))
    assert registry["constant"] is m
    assert base.rank(graph, "constant", [0], 7).tolist() == [0.25] * 5


def test_needs_seeds(graph, registry):
    m = base.register(Constant())
    assert np.isnan(base.rank(graph, "constant", [], 7)).all()
    assert m.calls == 0  # the method is not called without seeds
    m.needs_seeds = False
    assert base.rank(graph, "constant", [], 7).tolist() == [1.0] * 5


def test_builtin_seed_handling(graph):
    assert np.isnan(base.rank(graph, "ppr0.5", [], 0)).all()
    assert base.rank(graph, "degree", [], 0).tolist() == graph.deg.tolist()
    sp = base.rank(graph, "shortest", [0], 0)
    assert sp[:3].tolist() == [0.0, -1.0, -2.0] and np.isnan(sp[3:]).all()


def test_ppr_by_degree(graph):
    x = base.rank(graph, "ppr0.85", [0], 0)
    y = base.rank(graph, "ppr0.85_deg", [0], 0)
    assert np.allclose(y, x / np.maximum(graph.deg, 1))
    assert y[1] == pytest.approx(x[1] / 2)  # b has degree 2


def test_registry_errors(graph, registry):
    base.register(Constant())
    with pytest.raises(ValueError, match="already registered"):
        base.register(Constant())
    with pytest.raises(TypeError):
        base.register(object())
    nameless = Constant()
    nameless.name = ""
    with pytest.raises(ValueError, match="empty name"):
        base.register(nameless)
    with pytest.raises(ValueError, match="unknown method"):
        base.rank(graph, "no-such-method", [0], 0)


def test_wrong_length_rejected(graph, registry):
    bad = Constant(length=3)
    bad.name = "short"
    base.register(bad)
    with pytest.raises(ValueError, match="shape"):
        base.rank(graph, "short", [0], 0)
