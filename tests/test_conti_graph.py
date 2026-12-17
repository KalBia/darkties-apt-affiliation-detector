"""Tests of darkties.graphs.conti_graph (verification of the authors' graph + rebuild from the logs) on a tiny
synthetic leak. Run:
    uv run pytest tests/test_conti_graph.py

Checks: alias merging, the stage counts (pair histories -> two-sided -> after the glitch removal), the encrypted
message filter, the conversation-unit count with the dynamic threshold tau (90th percentile of the gaps, clipped to
30 min ... 12 h; <= 4 gaps -> tau = 30 min), the graphml round trip of the authors' graph, and the DOCTYPE safety
assert. Mutations of TAU_MIN / TAU_MAX / P / ENCRYPTED must be detected (a test must be able to fail).
"""

import io
import json
import os
import re
import tempfile
from datetime import datetime, timedelta

import networkx as nx
import pytest

from darkties.graphs import conti_graph as C

# the encrypted-message marker of the real leak, written out so that a mutation of C.ENCRYPTED is detectable
ENC = "[Ошибка: сообщение зашифровано, и невозможно его расшифровать.]"
BASE = datetime(2021, 1, 1, 10, 0, 0)


def msg(f, t, sec, body):
    return {"from": f, "to": t, "ts": (BASE + timedelta(seconds=sec)).isoformat(), "body": body}


def build_raw(folder):
    raw = os.path.join(folder, "raw")
    os.makedirs(raw)
    with open(os.path.join(raw, "user_match_list.json"), "w", encoding="utf-8") as f:
        json.dump([{"primary": "A", "aliases": ["a1", "A2"]}, {"primary": "B"}, {"primary": "C"}, {"primary": "D"}], f)
    msgs = [
        msg("a1", "B", 0, "hello"),  # pair (A,B): two messages, one gap of 600 s <= tau -> 1 unit
        msg("B", "A2", 600, "hi"),
        msg("A", "C", 3600, "x"),  # pair (A,C): echo glitch (2 messages, same body) -> removed
        msg("C", "A", 3660, "x"),
        msg("A", "D", 7200, ENC),  # pair (A,D): encrypted message removed, 2 left, gap 60 s -> 1 unit
        msg("D", "A", 7260, "ok"),
        msg("A", "D", 7320, "ok2"),
        msg("C", "D", 10800, ENC),  # pair (C,D): all encrypted -> dropped by the encrypted filter
        msg("D", "C", 10860, ENC),
        msg("C", "D", 10920, ENC),
        # pair (B,C): 6 messages, gaps [100, 3000, 3000, 3000, 3000] s; p90 = 3000 s = tau -> no gap above -> 1 unit
        msg("B", "C", 14400, "b1"),
        msg("C", "B", 14500, "c1"),
        msg("B", "C", 17500, "b2"),
        msg("C", "B", 20500, "c2"),
        msg("B", "C", 23500, "b3"),
        msg("C", "B", 26500, "c3"),
    ]
    with open(os.path.join(raw, "chat_logs.json"), "w", encoding="utf-8") as f:
        json.dump(msgs, f)
    with open(os.path.join(raw, "jabber_logs.json"), "w", encoding="utf-8") as f:
        json.dump([], f)
    return raw


def check_conti(folder):
    errors = []
    raw = build_raw(folder)
    f = io.StringIO()
    units = C.rebuild(raw, f)
    stages = {k: int(v) for k, v in re.findall(r"(\w+)\s+paper\s+\d+\s+rebuilt\s+(\d+)", f.getvalue())}
    if stages != {"pair_histories": 5, "two_sided": 5, "after_glitch": 4, "users": 4, "units": 3}:
        errors.append(f"stages: {stages}")
    if units != {("A", "B"): 1, ("A", "D"): 1, ("B", "C"): 1}:
        errors.append(f"units: {units}")
    # the authors' graph: graphml round trip, and a graphml with a DOCTYPE rejected before parsing
    G = nx.Graph()
    G.add_edge("A", "B", weight=1)
    G.add_edge("B", "C", weight=2)
    G.nodes["A"]["gmm_cluster"] = 0
    nx.write_graphml(G, os.path.join(raw, "graph_clusters.graphml"))
    G2 = C.authors_graph(raw, io.StringIO())
    if set(G2.nodes) != {"A", "B", "C"} or G2["B"]["C"]["weight"] != 2:
        errors.append("graphml round trip")
    bad = os.path.join(folder, "bad")
    os.makedirs(bad)
    with open(os.path.join(bad, "graph_clusters.graphml"), "w", encoding="utf-8") as f:
        f.write('<?xml version="1.0"?><!DOCTYPE graph SYSTEM "x.dtd"><graph></graph>')
    try:
        C.authors_graph(bad, io.StringIO())
        errors.append("DOCTYPE not rejected")
    except AssertionError:
        pass
    return errors


def test_conti_graph():
    with tempfile.TemporaryDirectory() as folder:
        assert check_conti(folder) == []


MUTATIONS = {
    "tau_min ignored": lambda mp: mp.setattr(C, "TAU_MIN", 0),
    "tau_max clipped away": lambda mp: mp.setattr(C, "TAU_MAX", 1000),
    "percentile changed": lambda mp: mp.setattr(C, "P", 10),
    "encrypted not filtered": lambda mp: mp.setattr(C, "ENCRYPTED", "[other]"),
}


@pytest.mark.parametrize("mutation", list(MUTATIONS))
def test_mutation_detected(monkeypatch, mutation):
    """Every mutation must change the rebuilt units (a test must be able to fail); monkeypatch restores the module."""
    MUTATIONS[mutation](monkeypatch)
    with tempfile.TemporaryDirectory() as folder:
        assert check_conti(folder) != []
