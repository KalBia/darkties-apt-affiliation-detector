"""Tests of the fold generator (darkties.evaluation.folds with label_blocks, fold_schemes), reference methods
(darkties.ranking.baselines) and the runner (darkties.evaluation.runner with fold_scores, permutation_tests,
matched_negatives, strata) on a synthetic world with a known answer. Run:
    uv run pytest tests/test_folds_runner.py
The world, its folds (p/) and the reference rankings (r/) are built once per module (fixtures `world`, `rankings`).
"""

import csv
import json
import math
import os
import shutil

import networkx as nx
import numpy as np
import pytest

from darkties.common.io import sha256_file as sha
from darkties.evaluation import fold_schemes as FSC
from darkties.evaluation import fold_scores as FS
from darkties.evaluation import folds as BF
from darkties.evaluation import label_blocks as LB
from darkties.evaluation import runner as EF
from darkties.evaluation.metrics import evaluate, read_ranking
from darkties.ranking import baselines as BR
from darkties.ranking.graph import Graph

PERM = 2000
CLASS = LB.CLASS_UNIT
NULL = "null"


def write(sc, fields, rows):
    with open(sc, "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(fields)
        w.writerows(rows)


def read(sc):
    return list(csv.DictReader(open(sc, encoding="utf-8")))


def build_world(d):
    """Forum f1: 400 random personas + group G1 (5 blocks by the rules, densely connected) and G2 (2 blocks)."""
    rng = np.random.default_rng(7)
    others = [f"u{i:03d}" for i in range(400)]
    g1 = ["g1a", "g1b", "g2", "g3", "dup", "g6"]
    spec = ["c1", "c2", "mix", "g7", "g9"]
    nodes = others + g1 + spec
    edges = set()
    for i in range(len(nodes)):
        for j in range(i + 1, len(nodes)):
            p = 0.7 if (nodes[i] in g1 and nodes[j] in g1) else 0.012
            if rng.random() < p:
                edges.add((nodes[i], nodes[j]))
    for x in spec + g1:  # every labelled persona has at least one edge
        edges.add((x, others[int(rng.integers(400))]))
    write(f"{d}/f1.csv", ["source", "target", "weight"], [(u, v, 1) for u, v in sorted(edges)])
    write(f"{d}/f2.csv", ["source", "target", "weight"], [("g1x", "v1", 1), ("v1", "v2", 1)])
    F = ["nick", "group", "group_type", "level", "tier", "source", "public_date", "actor_id", "group_id"]
    lab = [
        ("A1", "G1", "financial", "L3", "gold", "indictment X para. 3 p. 2", "2020", "a1", "G1"),
        ("A1b", "G1", "financial", "L3", "gold", "indictment X para. 4 p. 2", "2020", "a1", "G1"),
        ("A2", "G1", "financial", "L3", "gold", "indictment X para. 5", "2020", "a2", "G1"),
        ("A3", "G1", "financial", "L3", "gold", "OFAC press release 2023 (j1)", "2023", "a3", "G1"),
        ("Dup", "G1", "financial", "L3", "gold", "complaint Y p. 9", "2021", "a4", "G1"),
        ("Dup", "G1", "financial", "L3", "gold", "DOJ press release 2020", "2020", "a5", "G1b"),
        ("A6", "G1", "financial", "L3", "gold", "OFAC press release 2023 (j1)", "2023", "a6", "G1"),
        ("A7", "G1", "financial", "L3", "gold", "indictment Z", "2020", "a7", "G1"),
        ("A8", "G1", "financial", "L3", "gold", "indictment Z", "2020", "a8", "G1"),
        ("A9", "G1", "financial", "L2", "gold", "indictment Z", "2020", "a9", "G1"),
        ("Mix", "G1", "financial", "L3", "gold", "indictment W", "2020", "x1", "G1"),
        ("Mix", "G2", "state", "L3", "gold", "indictment V", "2020", "y1", "G2"),
        ("C1", "G2", "state", "L3", "gold", "DOJ press release 2019", "2019", "c1", "G2"),
        ("C2", "G2", "state", "L3", "gold", "DOJ press release 2018", "2018", "c2", "G2"),
    ]
    write(f"{d}/lab.csv", F, lab)
    # G1b: a second group_id with the same ATT&CK id as G1 (like conti_trickbot / trickbot)
    write(
        f"{d}/gr.csv",
        ["group_id", "name", "type", "attck", "notes"],
        [
            ("G1", "G1", "financial", "G9001", ""),
            ("G1b", "G1b", "financial", "G9001", ""),
            ("G2", "G2", "state", "", ""),
        ],
    )
    mt = [
        ("A1", "f1:g1a", "credible", ""),
        ("A1b", "f1:g1b", "credible", ""),
        ("A1", "f2:g1x", "credible", ""),
        ("A2", "f1:g2", "credible", ""),
        ("A3", "f1:g3", "credible", ""),
        ("Dup", "f1:dup", "credible", ""),
        ("A6", "f1:g6", "credible", ""),
        ("A7", "f1:g7", "possible", ""),
        ("A8", "f1:u005", "excluded", ""),
        ("A9", "f1:g9", "credible", ""),
        ("Mix", "f1:mix", "credible", ""),
        ("C1", "f1:c1", "credible", ""),
        ("C2", "f1:c2", "credible", ""),
    ]
    write(f"{d}/mt.csv", ["nick", "persona", "verdict", "actor_id"], mt)
    G = nx.Graph()
    G.add_edges_from((f"f1:{u}", f"f1:{v}") for u, v in edges)
    write(
        f"{d}/features.csv",
        ["persona", "posts", "tenure"],
        [(p, 3 * G.degree(p) + int(rng.integers(5)), int(rng.integers(30, 3000))) for p in sorted(G.nodes)],
    )
    return G


def generate(d, out, *extra, matches="mt.csv"):
    return BF.main(
        [
            "--labels",
            f"{d}/lab.csv",
            "--groups",
            f"{d}/gr.csv",
            "--matches",
            f"{d}/{matches}",
            "--population-graph",
            f"f1={d}/f1.csv",
            "--population-graph",
            f"f2={d}/f2.csv",
            "--out",
            out,
            "--null",
            "20",
            *extra,
        ]
    )


def code(fun, *args, **kw):
    try:
        return fun(*args, **kw)
    except SystemExit as e:
        return e.code


@pytest.fixture(scope="module")
def world(tmp_path_factory):
    """(directory, networkx graph of f1): synthetic world with the folds of the default run in <d>/p."""
    d = str(tmp_path_factory.mktemp("folds"))
    Gnx = build_world(d)
    assert generate(d, f"{d}/p") == 0
    return d, Gnx


@pytest.fixture(scope="module")
def rankings(world):
    """Directory with reference rankings (<d>/r: all baselines + an oracle ranking) for the folds in <d>/p."""
    d, _ = world
    assert BR.main(["--folds", f"{d}/p", "--graph", f"f1={d}/f1.csv", "--out", f"{d}/r"]) == 0
    oracle(d, f"{d}/p", f"{d}/r")
    return d


def test_generator(world):
    d, _ = world
    man = json.load(open(f"{d}/p/manifest.json", encoding="utf-8"))
    assert set(man["units"]) == {"f1__G1", "f1__G2"}, man["units"].keys()
    # provenance: checksums of every module of the generator, each equal to the file on disk
    code = {os.path.basename(p): sha(p) for p in (BF.__file__, LB.__file__, FSC.__file__)}
    assert man["code_sha256"] == code
    rej = {o["unit"]: o for o in man["rejected"]}
    assert "f2__G1" in rej and "blocks 1" in rej["f2__G1"]["reason"]
    j = man["units"]["f1__G1"]
    # blocks: a1 (2 personas), a2, a3, a4+a5 (shared nick; a5 has a label in G1b), a6 → with the group_id unit
    # the dup block is AMBIGUOUS (a5 has no G1) — 4 blocks remain
    assert j["blocks"] == 4 and ["a4", "a5"] in j["ambiguous_blocks"] and ["x1", "y1"] in j["ambiguous_blocks"]
    bl = read(f"{d}/p/f1__G1/blocks.csv")
    assert {w["persona"] for w in bl} == {"f1:g1a", "f1:g1b", "f1:g2", "f1:g3", "f1:g6"}
    assert len({w["block"] for w in bl if w["persona"] in ("f1:g1a", "f1:g1b")}) == 1  # one actor = one block
    fo = read(f"{d}/p/f1__G1/folds.csv")
    loo = [w for w in fo if w["scheme"] == "loo"]
    excl = {w["persona"] for w in loo if w["role"] == "excluded" and w["fold_id"] == "loo_b01"}
    assert excl == {"f1:c1", "f1:c2", "f1:mix", "f1:g7", "f1:g9", "f1:dup"}, excl  # u005 ("excluded") is ordinary
    test_once = {}
    for w in loo:
        if w["role"] == "test":
            test_once.setdefault(w["block"], set()).add(w["fold_id"])
    assert all(len(v) == 1 for v in test_once.values()) and len(test_once) == 4
    # curve: m = 4 → s = 1, 2; C(3,1) + C(3,2) = 6 folds per block
    assert j["folds"]["curve"] == 24 and j["folds"]["evidence"] == 1 and "block" not in j["folds"]
    ev = [w for w in fo if w["scheme"] == "evidence"]
    assert {w["persona"] for w in ev if w["role"] == "seed"} == {"f1:g1a", "f1:g1b", "f1:g2"}
    assert {w["persona"] for w in ev if w["role"] == "test"} == {"f1:g3", "f1:g6"}
    assert j["folds"]["document"] == 2  # {a1, a2} (indictment X) and {a3, a6} (OFAC j1)
    nul = read(f"{d}/p/f1__G1/folds_null.csv")
    assert len({w["fold_id"] for w in nul}) == 20 * 4
    sets = [
        {w["persona"] for w in nul if w["fold_id"].startswith(f"{NULL}{r:04d}_") and w["role"] == "test"}
        for r in (1, 2)
    ]
    labelled = {"f1:g1a", "f1:g1b", "f1:g2", "f1:g3", "f1:g6", "f1:c1", "f1:c2", "f1:mix", "f1:g7", "f1:g9", "f1:dup"}
    assert sets[0] != sets[1] and not (sets[0] & labelled)
    # ATT&CK unit: G1 and G1b = G9001 → the dup block returns (5 blocks); G2 without attck → key G2
    assert generate(d, f"{d}/pa", "--unit", "attck", "--schemes", "loo") == 0
    ma = json.load(open(f"{d}/pa/manifest.json", encoding="utf-8"))
    assert set(ma["units"]) == {"f1__G9001", "f1__G2"} and ma["units"]["f1__G9001"]["blocks"] == 5
    bla = read(f"{d}/pa/f1__G9001/blocks.csv")
    assert [w["actors"] for w in bla if w["persona"] == "f1:dup"] == ["a4|a5"]


def test_categories(world):
    """Decision 7 (protocol §3.1): category `outside` skipped, `collaboration` = L2; unit `class`; scheme `group`
    (leave one group out)."""
    d, _ = world
    FG = ["group_id", "name", "type", "category", "attck", "notes"]

    def gen(cat_g2, mt, out, *extra):
        write(
            f"{d}/gr_cat.csv",
            FG,
            [
                ("G1", "G1", "financial", "apt", "G9001", ""),
                ("G1b", "G1b", "financial", "apt", "G9001", ""),
                ("G2", "G2", "state", cat_g2, "", ""),
            ],
        )
        return BF.main(
            [
                "--labels",
                f"{d}/lab.csv",
                "--groups",
                f"{d}/gr_cat.csv",
                "--matches",
                mt,
                "--population-graph",
                f"f1={d}/f1.csv",
                "--out",
                f"{d}/{out}",
                "--null",
                "0",
                *extra,
            ]
        )

    def man(out):
        return json.load(open(f"{d}/{out}/manifest.json", encoding="utf-8"))

    # 1. G2 "outside" → no G2 unit; its personas are still excluded (not negatives)
    assert gen("outside", f"{d}/mt.csv", "k1", "--schemes", "loo") == 0
    assert set(man("k1")["units"]) == {"f1__G1"}
    fo = read(f"{d}/k1/f1__G1/folds.csv")
    assert {"f1:c1", "f1:c2"} <= {w["persona"] for w in fo if w["fold_id"] == "loo_b01" and w["role"] == "excluded"}
    # 2. G2 "collaboration" = L2: with --levels L3 it is out, with L2,L3 it is in (c1, c2; mix ambiguous)
    assert gen("collaboration", f"{d}/mt.csv", "k2", "--schemes", "loo") == 0
    assert set(man("k2")["units"]) == {"f1__G1"}
    assert gen("collaboration", f"{d}/mt.csv", "k3", "--schemes", "loo", "--levels", "L2,L3") == 0
    j = man("k3")["units"]
    assert set(j) == {"f1__G1", "f1__G2"} and j["f1__G2"]["blocks"] == 2 and j["f1__G1"]["blocks"] == 5  # + a9 (L2)
    # 3. unit "class": G1, G1b and G2 together; dup (a4 G1 + a5 G1b) and mix (x1 G1 + y1 G2) are ordinary blocks
    assert (
        gen("collaboration", f"{d}/mt.csv", "k4", "--unit", "class", "--levels", "L2,L3", "--schemes", "loo,group") == 0
    )
    j = man("k4")["units"][f"f1__{CLASS}"]
    assert j["blocks"] == 9 and j["block_groups"] == ["G1", "G1b", "G2"], j
    assert j["folds"]["group"] == 0  # mix joins G1 and G2 → one superblock → no leakage-free fold
    bl = read(f"{d}/k4/f1__{CLASS}/blocks.csv")
    assert {w["groups"] for w in bl if w["persona"] == "f1:mix"} == {"G1|G2"}
    # 4. without the actor joining groups → 2 superblocks: {G1, G1b} and {G2}
    write(
        f"{d}/mt_no_mix.csv",
        ["nick", "persona", "verdict", "actor_id"],
        [r for r in csv.reader(open(f"{d}/mt.csv", encoding="utf-8")) if r[0] not in ("nick", "Mix")],
    )
    assert (
        gen(
            "collaboration",
            f"{d}/mt_no_mix.csv",
            "k5",
            "--unit",
            "class",
            "--levels",
            "L2,L3",
            "--schemes",
            "loo,group",
        )
        == 0
    )
    j = man("k5")["units"][f"f1__{CLASS}"]
    assert j["blocks"] == 8 and j["folds"]["group"] == 2
    fo = read(f"{d}/k5/f1__{CLASS}/folds.csv")
    gr_f = {}
    for w in fo:
        if w["scheme"] == "group":
            gr_f.setdefault(w["fold_id"], {}).setdefault(w["role"], set()).add(w["persona"])
    test_g2 = [x for x in gr_f.values() if x.get("test") == {"f1:c1", "f1:c2"}]
    assert len(test_g2) == 1 and test_g2[0]["seed"] == {
        "f1:g1a",
        "f1:g1b",
        "f1:g2",
        "f1:g3",
        "f1:dup",
        "f1:g6",
        "f1:g9",
    }, test_g2
    # 5. bad category → exit code 2
    assert code(gen, "unknown", f"{d}/mt.csv", "k6") == 2


def test_deterministic(world):
    d, _ = world
    assert generate(d, f"{d}/p2") == 0
    for f in ["folds.csv", "folds_null.csv", "population.csv", "blocks.csv"]:
        assert sha(f"{d}/p/f1__G1/{f}") == sha(f"{d}/p2/f1__G1/{f}"), f
    assert generate(d, f"{d}/p3", "--seed", "1") == 0
    assert sha(f"{d}/p/f1__G1/folds_null.csv") != sha(f"{d}/p3/f1__G1/folds_null.csv")


def test_validation_fails(world):
    d, _ = world
    fo = read(f"{d}/p/f1__G1/folds.csv")
    blocks = sorted({w["block"] for w in fo if w["block"]})
    FSC.validate(fo, blocks)
    bad = [dict(w) for w in fo]
    for w in bad:  # leakage: a persona of a seed block in the test of the same fold
        if w["fold_id"] == "loo_b01" and w["role"] == "seed":
            w["role"] = "test"
            break
    for case in (bad, [w for w in fo if w["fold_id"] != "loo_b02"]):
        with pytest.raises(LB.ValidationError):
            FSC.validate(case, blocks)
    # a match row whose pseudonym is not in the labels (written to a copy, the shared mt.csv stays intact)
    shutil.copy(f"{d}/mt.csv", f"{d}/mt_typo.csv")
    with open(f"{d}/mt_typo.csv", "a", encoding="utf-8") as f:
        f.write("Typo,f1:u001,credible,\n")
    assert code(generate, d, f"{d}/pz", matches="mt_typo.csv") == 2


def test_baselines(world):
    d, Gnx = world
    G = Graph(f"{d}/f1.csv", "f1")
    z = [G.idx["f1:g1a"], G.idx["f1:g3"]]
    for a in (0.5, 0.85):
        pr = nx.pagerank(Gnx, alpha=a, personalization={G.nodes[i]: 1 for i in z}, tol=1e-12, max_iter=10000)
        mine = BR.rank(G, f"ppr{a}", z, 0)
        assert max(abs(pr[p] - mine[G.idx[p]]) for p in Gnx.nodes) < 1e-9
    dist = nx.multi_source_dijkstra_path_length(Gnx, [G.nodes[i] for i in z])
    sp = BR.rank(G, "shortest", z, 0)
    assert all((np.isnan(sp[G.idx[p]]) if p not in dist else sp[G.idx[p]] == -dist[p]) for p in Gnx.nodes)
    cn = {p: 0 for p in Gnx.nodes}
    for s in z:
        for w in Gnx[G.nodes[s]]:
            for v in Gnx[w]:
                cn[v] += 1
    ws = BR.rank(G, "common", z, 0)
    assert all(ws[G.idx[p]] == cn[p] for p in Gnx.nodes)
    assert np.array_equal(BR.rank(G, "random", z, 5), BR.rank(G, "random", [], 5))
    # PPR = networkx to 1e-9; shortest path and common neighbours = explicit enumeration


def oracle(d, folds_dir, out):
    """ "Oracle" ranking: the fold's test personas on top — to check R@k = 1."""
    man = json.load(open(f"{folds_dir}/manifest.json", encoding="utf-8"))
    for u in man["units"]:
        os.makedirs(f"{out}/oracle/{u}", exist_ok=True)
        pop = [w["persona"] for w in read(f"{folds_dir}/{u}/population.csv")]
        for fid, fd in BR.read_folds(f"{folds_dir}/{u}/folds.csv").items():
            t = {p for p, _ in fd["test"]}
            write(f"{out}/oracle/{u}/{fid}.csv", ["persona", "score"], [(p, 1.0 if p in t else 0.0) for p in pop])


def run_eval(d, *extra):
    return EF.main(
        [
            "--folds",
            f"{d}/p",
            "--rankings",
            f"{d}/r",
            "--out",
            f"{d}/w.json",
            "--perm",
            str(PERM),
            "--graph",
            f"f1={d}/f1.csv",
            *extra,
        ]
    )


def test_runner(rankings):
    d = rankings
    assert run_eval(d, "--features", f"{d}/features.csv", "--null-method", "ppr0.5", "--per-block", f"{d}/nb.csv") == 0
    W = json.load(open(f"{d}/w.json", encoding="utf-8"))
    ide = W["methods"]["oracle"]["schemes"]["loo"]
    assert all(abs(ide["descriptive"][m] - 1) < 1e-12 for m in ("R@10", "R@50", "R@200"))
    # AUC: the two personas of actor a1 tie and count each other as negatives (approximation of order 1/N, docstring)
    assert 0.998 < ide["descriptive"]["AUC"] < 1
    assert ide["conditional_test"]["R@10"]["p_conditional"] < 0.01
    assert ide["matched"]["value"] == 1.0 and ide["matched"]["sets"] == 5 + 2
    # noise f = 0.2: 1 best block from each unit (ceil(0.2·4) = ceil(0.2·2) = 1)
    nz = ide["worst_case_noise"]["0.2"]["R@50"]
    assert nz["removed_blocks"] == 2 and nz["blocks_before"] == 6
    rnd = W["methods"]["random"]["schemes"]["loo"]["conditional_test"]["R@50"]
    assert 0.08 < rnd["random_mean"] < 0.16, rnd  # ≈ 50 / about 400 personas of the evaluated population
    ppr = W["methods"]["ppr0.5"]["schemes"]["loo"]
    assert ppr["full_test"]["R@50"]["null_sets"] == 20
    assert ppr["descriptive"]["R@50"] > rnd["value"]
    assert W["methods"]["ppr0.5"]["confirmatory"]["test_for_R@50"] == "full"
    assert ppr["worst_case_noise"]["0.2"]["R@50"]["value"] <= ppr["descriptive"]["R@50"] + 1e-12
    assert set(ppr["strata"]) == {"tier", "seed_centrality", "reachable", "tie_to_seed"}
    cr = W["methods"]["ppr0.5"]["schemes"]["curve"]["by_seed_count"]
    assert set(cr) == {"1", "2"}
    nb = read(f"{d}/nb.csv")
    # paired comparison: the runner's Monte Carlo p = the exact p from a full enumeration of 2^6 sign patterns
    for mm in ("R@50", "AUC"):
        o = {(x["a"], x["b"]): x for x in W["comparisons"][f"loo|{mm}"]}[("oracle", "random")]
        v = {(w["method"], w["unit"], w["block"]): float(w[mm]) for w in nb if w["scheme"] == "loo"}
        kl = sorted({(u, b) for _, u, b in v})
        Bu = {u: sum(1 for uu, _ in kl if uu == u) for u, _ in kl}
        wg = np.array([1 / len(Bu) / Bu[u] for u, _ in kl])
        diff = np.array([v[("oracle", u, b)] - v[("random", u, b)] for u, b in kl])
        signs = np.array(list(np.ndindex(*(2,) * len(kl)))) * 2 - 1
        p_ex = float((np.abs(signs * diff @ wg) >= abs(wg @ diff) - 1e-12).mean())
        assert abs(o["diff_a_minus_b"] - wg @ diff) < 1e-12
        assert abs(o["p_two_sided"] - p_ex) < 4 * math.sqrt(p_ex * (1 - p_ex) / PERM) + 2 / PERM, (mm, o, p_ex)
        assert o["p_holm"] >= o["p_two_sided"]
    assert {w["actors"] for w in nb if w["scheme"] == "loo" and w["unit"] == "f1__G1"} == {"a1", "a2", "a3", "a6"}


def test_agreement_with_metrics(rankings):
    """Fold with one test persona: R@k = P@k·k from evaluation.metrics, identical AUC (independent implementation)."""
    d = rankings
    fd = BR.read_folds(f"{d}/p/f1__G1/folds.csv", {"loo"})
    fid = next(f for f, v in fd.items() if len(v["test"]) == 1)
    pop = [w["persona"] for w in read(f"{d}/p/f1__G1/population.csv")]
    for m in ("ppr0.5", "degree", "shortest"):
        rk = read_ranking(f"{d}/r/{m}/f1__G1/{fid}.csv")
        P = FS.Fold(pop, fd[fid], rk, [10, 50, 200], [])
        E = [p for p in pop if p not in set(fd[fid]["seed"]) and p not in fd[fid]["excl"]]
        t = fd[fid]["test"][0][0]
        o = evaluate(
            np.array([rk.get(p, -np.inf) for p in E]),
            np.array([1.0 if p == t else 0.0 for p in E]),
            [10, 50, 200],
            nperm=10,
        )["metrics"]
        i = P.test[0][2]
        for k in (10, 50, 200):
            assert abs(P.arr[f"R@{k}"][i] - o[f"P@{k}"]["value"] * k) < 1e-12
        assert abs(P.arr["AUC"][i] - o["AUC"]["value"]) < 1e-12


def test_counting_vs_sorting():
    """Two ways of computing (sorting in Fold — conditional test; counting — full test) must agree with ties;
    a mutation of counting (>= instead of >) must be detected."""
    rng = np.random.default_rng(3)
    pop = [f"f:p{i}" for i in range(300)]
    rk = {p: float(rng.integers(0, 12)) for p in pop[:250]}  # many ties + 50 without a score
    fd = {"seed": ["f:p0"], "test": [("f:p5", "b1"), ("f:p260", "b2")], "excl": {"f:p7"}, "seed_blocks": 1}
    P = FS.Fold(pop, fd, rk, [10, 50, 200], [])
    E = [p for p in pop if p not in ("f:p0", "f:p7")]
    w_E = np.array([rk.get(p, -np.inf) for p in E])
    bad = 0
    for i in range(len(E)):
        ab, ti = FS.persona_counts(w_E, w_E[i])
        for k in (10, 50, 200):
            assert abs(FS.hit(k, ab, ti) - P.arr[f"R@{k}"][i]) < 1e-12
        ab2 = int((w_E >= w_E[i]).sum()) - 1
        bad += any(abs(FS.hit(k, ab2, ti) - P.arr[f"R@{k}"][i]) > 1e-12 for k in (10, 50, 200))
    assert bad > 0  # the mutation (>= instead of >) is detected


def test_runner_errors(rankings):
    """Missing ranking file and a ranking inconsistent with the method → exit code 2 (files restored afterwards)."""
    d = rankings
    sc = f"{d}/r/degree/f1__G1/loo_b02.csv"
    shutil.move(sc, sc + ".bak")
    try:
        assert code(run_eval, d, "--methods", "degree") == 2
    finally:
        shutil.move(sc + ".bak", sc)
    sc = f"{d}/r/ppr0.5/f1__G1/loo_b01.csv"
    shutil.copy(sc, sc + ".bak")
    try:
        rows = read(sc)
        rows[0]["score"] = str(float(rows[0]["score"]) * 1.01 + 1e-6)
        write(sc, ["persona", "score"], [(w["persona"], w["score"]) for w in rows])
        assert code(run_eval, d, "--methods", "ppr0.5", "--null-method", "ppr0.5", "--schemes", "loo") == 2
    finally:
        shutil.move(sc + ".bak", sc)


def test_in_memory_provider(rankings):
    """Evaluation with rankings computed in memory (E6 track, darkties.experiments.e6.protocol) = evaluation from
    files (E2b track)."""
    d = rankings
    G = Graph(f"{d}/f1.csv", "f1")
    fo = {u: BR.read_folds(f"{d}/p/{u}/folds.csv") for u in ("f1__G1", "f1__G2")}

    def provider(m, u, fid):
        z = [G.idx[p] for p in fo[u][fid]["seed"] if p in G.idx]
        s = BR.rank(G, m, z, BR.fold_seed(u, fid))
        return {p: float(x) for p, x in zip(G.nodes, s, strict=True) if not np.isnan(x)}

    arg = [
        "--folds",
        f"{d}/p",
        "--methods",
        "ppr0.5,shortest",
        "--schemes",
        "loo,document",
        "--perm",
        "500",
        "--quiet",
        "--null-method",
        "ppr0.5",
    ]
    A = EF.evaluate(arg + ["--rankings", f"{d}/r", "--graph", f"f1={d}/f1.csv"])
    B = EF.evaluate(arg, provider=provider, graphs={"f1": G})
    for m in ("ppr0.5", "shortest"):
        for s in ("loo", "document"):
            a, b = A["methods"][m]["schemes"][s], B["methods"][m]["schemes"][s]
            assert a["descriptive"] == b["descriptive"] and a["conditional_test"] == b["conditional_test"], (m, s)
    assert (
        A["methods"]["ppr0.5"]["schemes"]["loo"]["full_test"] == B["methods"]["ppr0.5"]["schemes"]["loo"]["full_test"]
    )
    assert A["comparisons"] == B["comparisons"]


def test_no_units(rankings):
    d = rankings
    assert generate(d, f"{d}/p0", "--min-blocks", "10") == 0
    assert EF.main(["--folds", f"{d}/p0", "--rankings", f"{d}/r", "--out", f"{d}/w0.json"]) == 0
    assert "note" in json.load(open(f"{d}/w0.json", encoding="utf-8"))
