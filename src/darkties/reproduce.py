"""DarkTies — reproduction driver for the feasibility tests (November 2026).

Re-creates the local data set and re-runs every analysis described in docs/feasibility_tests_2026-11.md, then
verifies the result against published checksums and key numbers (expected/).

Usage (from the repository root after `uv sync`; the data directory must be OUTSIDE version control — `data/` is
git-ignored):
    uv run python -I -X utf8 -m darkties.reproduce --data-dir data                 # everything
    uv run python -I -X utf8 -m darkties.reproduce --data-dir data --steps verify  # only checks
    uv run python -I -X utf8 -m darkties.reproduce --data-dir data --dry-run       # print the commands, run nothing
    uv run python -I -X utf8 -m darkties.reproduce --data-dir data --jobs 8        # parallel simulation runs

Steps: test (unit tests of the evaluation and linking tools, no data) → download (DOJ API in two pools, AZSecure via
Wayback Machine, Conti leak from the paper's repository, DOJ indictments via Wayback, OFAC SDN list — DOJ and OFAC are
live and change over time) → build (SQLite corpus, dates, seed list, Conti graph) → analyze (seed matching and metadata
review of the candidates (part 1 §3), L1 account linking (part 3 §1), contact identifiers (part 3 §4), forum names in
DOJ press releases and OFAC pseudonyms (part 3 §11), reply graphs (part 1 §4), quote graph and
its impact (part 3 §5), time-window graph regression (part 3 §7), semi-synthetic injection (part 1 §5), E6 with
robustness variants, seed noise and the quote-graph host (part 1 §6, part 2 §3-4, part 3 §5), E2b dry run on AZSecure
(part 2 §8, part 3 §3), E6 through the evaluation protocol (part 2 §9)) → verify (raw files, label lock, graphs, key
numbers). Reports: docs/feasibility_tests_2026-11.md (part 1), docs/feasibility_tests_2026-11_part2.md (part 2) and
docs/feasibility_tests_2026-12.md (part 3); protocol: docs/evaluation_protocol.md.

Hand-made inputs are versioned in the repository (inputs/) and copied into <data>/seeds/ by the step "inputs":
    labels_groups.csv     groups: id, name, type (financial | state | mixed), category (apt | collaboration | outside;
                          decision 7, protocol §3.1), MITRE ATT&CK id, notes
    labels_actors.csv     actors (one row per person, no real names): id, role, document linking the aliases
    labels_aliases.csv    aliases verified by hand in DOJ press releases, indictments and complaints: alias, actor,
                          group, level, tier, channel (forum), document, page, public date, notes. darkties.labels.seeds
                          validates the three tables and writes the seed list; Infraud/GozNym seeds are added
                          automatically
    conti_roles_doj.txt   personas whose roles are named in the DOJ TrickBot/Conti release of 2023-09-07
    candidates_metadata_review.txt
                          NICK@forum candidates selected for the metadata review (part 1 §3)
    candidates_reply_graph.txt
                          NICK@forum candidates reported in the reply-graph statistics (part 1 §4)
    persona_matches.csv   outcome of the metadata reviews of the seed-matching and L1 candidates (part 1 §3, part 2
                          §8, part 3 §2 and §11) as input to the fold generator:
                          nick, forum persona, verdict (credible | possible | excluded) — working artefact, not an
                          attribution
    l1_constraints.csv    periods in which an actor could not have posted (e.g. custody), from the documents (L1 filter)
    manual_contacts.csv   contact identifiers (ICQ, Jabber, e-mail) of DanaBot actors, read from the complaint by hand
An existing file in <data>/seeds/ is never overwritten; a differing one is reported. All inputs are frozen by
checksum (label lock, expected/derived.json → labels_lock_sha256; protocol §12): verify fails if any differs.

Each step is run as `python -I -X utf8 -m darkties.<package>.<module> ...` (tests: `python -I -X utf8 -m pytest
tests/<file>`) with the interpreter of the project environment (isolated mode: downloaded data cannot shadow modules).
The experimental parameters of the steps (forums, repetitions, variants, E2b label settings) are in
configs/reproduce.toml (--config); the published results in expected/ belong to that default file.
"""

import argparse
import csv
import importlib.metadata
import json
import os
import re
import sqlite3
import subprocess
import sys
import time
import tomllib

from darkties.common.io import sha256_file

ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))  # src/darkties -> repo
EXP = os.path.join(ROOT, "expected")
INPUTS = os.path.join(ROOT, "inputs")
TESTS = os.path.join(ROOT, "tests")
CONFIG = os.path.join(ROOT, "configs", "reproduce.toml")


def load_config(path):
    """Experimental parameters of the steps (configs/reproduce.toml): forums, repetitions, variants, E2b units."""
    with open(path, "rb") as f:
        return tomllib.load(f)


def copy_inputs(D):
    """Step "inputs": copy hand-made inputs from the repository into <data>/seeds/ (never overwrite)."""
    if not os.path.isdir(INPUTS):
        print(f"   no {os.path.normpath(INPUTS)} directory - nothing to copy")
        return 0
    target = os.path.join(D, "seeds")
    os.makedirs(target, exist_ok=True)
    differ = 0
    for n in sorted(os.listdir(INPUTS)):
        src, dst = os.path.join(INPUTS, n), os.path.join(target, n)
        data = open(src, "rb").read()
        if not os.path.exists(dst):
            open(dst, "wb").write(data)
            print(f"   copied {n}")
        elif open(dst, "rb").read() == data:
            print(f"   {n}: already present, identical")
        else:
            differ += 1
            print(f"   WARN {n}: already present and DIFFERENT from inputs/ - not overwritten")
    return 0 if differ == 0 else 1


def m(module):
    """Step that runs a module of the package: ("-m", "darkties.<module>")."""
    return ("-m", f"darkties.{module}")


def pytest_step(name, *extra):
    """Step that runs one test file from tests/ with pytest (no cache directory is written)."""
    return [("-m", "pytest"), "-q", "-p", "no:cacheprovider", os.path.join(TESTS, name), *extra]


def nonblank_lines(path):
    """Non-empty lines of a text file without line endings (argument lists stored in files)."""
    return [x.rstrip("\r\n") for x in open(path, encoding="utf-8") if x.strip()]


def protocol_args(p):
    """Trailing arguments of darkties.experiments.e6.protocol from a [e6.protocol] table of the configuration."""
    return [p["reps"], p["mapping"], p["visibility"], p["scenarios"], p["nperm"], p["full_perm"]]


def plan(D, cfg):
    def j(*p):
        return os.path.join(D, *p)

    e6 = cfg["e6"]
    forums_e6, mappings = e6["forums"], e6["mappings"]
    db = j("azsecure", "azsecure.sqlite")
    seeds = j("seeds", "seeds_v0.csv")
    roles = j("seeds", "conti_roles_doj.txt")
    st = []

    # batch: consecutive steps with the same batch name are independent of each other and may run in parallel
    # (--jobs N); every script seeds its own random generator, so the order does not change any result
    def add(grp, name, cmd, needs=(), out=None, batch=None):
        st.append((grp, name, cmd, list(needs), out, batch))

    # test (no data needed): unit tests of the evaluation tools on synthetic data with known answers
    add("test", "tests_common", pytest_step("test_common.py"), batch="tests")
    add("test", "tests_ranking_interface", pytest_step("test_ranking.py"), batch="tests")
    add("test", "tests_cli", pytest_step("test_cli.py"), batch="tests")
    add("test", "tests_reproduce_config", pytest_step("test_reproduce_config.py"), batch="tests")
    add("test", "tests_ranking_metrics", pytest_step("test_metrics.py"), batch="tests")
    add("test", "tests_folds_runner", pytest_step("test_folds_runner.py"), batch="tests")
    add("test", "tests_quotes", pytest_step("test_quote_graph.py"), batch="tests")
    add("test", "tests_l1_linking", pytest_step("test_account_linking.py"), batch="tests")
    add("test", "tests_contact_fields", pytest_step("test_profile_contacts.py"), batch="tests")
    add("test", "tests_contact_search", pytest_step("test_contact_search.py"), batch="tests")
    add("test", "tests_graph_windows", pytest_step("test_time_windows.py"), batch="tests")
    add("test", "tests_doj_press_releases", pytest_step("test_doj_press_releases.py"), batch="tests")
    add("test", "tests_forum_mentions", pytest_step("test_forum_mentions.py"), batch="tests")
    add("test", "tests_ofac_pseudonyms", pytest_step("test_ofac_pseudonyms.py"), batch="tests")
    add("test", "tests_expected", pytest_step("test_expected.py"), batch="tests")
    # download
    add("download", "doj_sweep", [m("acquisition.doj_press_releases"), j("doj_2026-11-17")])
    # further title words for the full-text search of forum names (part 3 §11); live API, changes over time
    add("download", "doj_extended", [m("acquisition.doj_press_releases_extended"), j("doj_extended")])
    add("download", "azsecure", [m("acquisition.azsecure"), j("azsecure")])
    add("download", "conti", [m("acquisition.conti"), j("conti")])
    add(
        "download",
        "doj_indictments",
        [m("acquisition.doj_indictments"), os.path.join(EXP, "doj_indictments.csv"), j("doj_indictments")],
    )
    add("download", "ofac", [m("acquisition.ofac"), j("ofac")])  # live list: changes over time (verify warns)
    # build
    add("build", "sqlite", [m("corpus.azsecure_sqlite"), j("azsecure")])
    add("build", "dates", [m("corpus.dates"), db])
    labels = [j("seeds", f"labels_{kind}.csv") for kind in ("groups", "actors", "aliases")]
    add("build", "inputs", "copy_inputs")  # internal step: inputs/ -> <data>/seeds/
    add("build", "seeds", [m("labels.seeds"), j("doj_2026-11-17", "doj_candidates.json"), j("seeds"), seeds], labels)
    add("build", "conti_graph", [m("graphs.conti_graph"), j("conti", "raw"), seeds, j("conti")], [seeds])
    add("build", "conti_nicks", [m("labels.conti_nicks"), j("conti", "raw"), j("conti", "conti_nicks.csv")])
    # analyze
    # exact and normalised match of seed aliases to forum authors (part 1 §3)
    seed_matches = j("azsecure", "seed_matches.csv")
    add("analyze", "seed_matching", [m("labels.seed_matching"), seeds, db, seed_matches], [seeds])
    # L1 account linking (transliteration, homoglyphs, leet, edit distance 1, profile slugs) with rarity of the nick
    # (Perito et al. 2011) and the time-impossibility filter; regression against the seed matching pair by pair
    # (part 3 §1)
    constraints = j("seeds", "l1_constraints.csv")
    add(
        "analyze",
        "l1_linking",
        [
            m("labels.account_linking"),
            "--seeds",
            seeds,
            "--db",
            db,
            "--out",
            j("azsecure", "l1_candidates.csv"),
            "--constraints",
            constraints,
            "--seed-matches",
            seed_matches,
        ],
        [seeds, constraints, seed_matches],
    )
    # known contact identifiers (DanaBot complaint by hand; e-mails of OFAC CYBER entries) in profile fields and posts
    # (part 3 §4)
    contacts_m = j("seeds", "manual_contacts.csv")
    contacts_o = j("ofac", "ofac_cyber_contacts.csv")
    add(
        "analyze", "contact_fields", [m("labels.profile_contacts"), j("azsecure"), j("azsecure", "author_contacts.csv")]
    )
    add(
        "analyze",
        "ofac_contacts",
        [m("labels.ofac_contacts"), j("ofac", "raw"), labels[2], contacts_o],
        [j("ofac", "raw", "SDN.CSV"), labels[2]],
    )
    add(
        "analyze",
        "contact_search",
        [
            m("labels.contact_search"),
            "--azsecure",
            j("azsecure"),
            "--db",
            db,
            "--contacts",
            contacts_m,
            contacts_o,
            "--out",
            j("azsecure", "contact_matches.csv"),
        ],
        [contacts_m, contacts_o],
    )
    # pseudonyms of persons on the OFAC list (CYBER programs) that are not yet seeds, and L1 linking of them to the
    # AZSecure accounts (part 3 §11); the OFAC list is live, so the counts can change over time
    ofac_new = j("ofac", "ofac_new_pseudonyms.csv")
    add(
        "analyze",
        "ofac_pseudonyms",
        [m("labels.ofac_pseudonyms"), j("ofac", "raw"), seeds, ofac_new],
        [j("ofac", "raw", "SDN.CSV"), seeds],
    )
    add(
        "analyze",
        "l1_linking_ofac",
        [
            m("labels.account_linking"),
            "--seeds",
            ofac_new,
            "--db",
            db,
            "--out",
            j("azsecure", "l1_candidates_ofac.csv"),
            "--constraints",
            constraints,
        ],
        [ofac_new, constraints],
    )
    # names of the AZSecure forums in the full text of both pools of DOJ press releases (part 3 §11)
    doj_pools = [j("doj_2026-11-17", "doj_raw.json"), j("doj_extended", "doj_raw.json")]
    add(
        "analyze",
        "forum_mentions",
        [m("labels.forum_mentions"), "--releases", *doj_pools, "--out", j("doj_extended", "forum_mentions.json")],
        doj_pools,
        out=j("doj_extended", "forum_mentions.txt"),
    )
    # metadata profile of the candidates for the review by hand (part 1 §3);
    # ("@lines", path) = NICK@forum list read when the step runs
    add(
        "analyze",
        "candidate_metadata",
        [
            m("labels.candidate_metadata"),
            db,
            j("azsecure", "candidate_metadata.txt"),
            ("@lines", j("seeds", "candidates_metadata_review.txt")),
        ],
        [j("seeds", "candidates_metadata_review.txt")],
    )
    # thread-structure profile and reply graphs, variant (b) (part 1 §4)
    add("analyze", "thread_profile", [m("graphs.thread_profile"), db, j("azsecure", "thread_profile.txt")])
    add(
        "analyze",
        "reply_graphs",
        [
            m("graphs.reply_graph"),
            db,
            j("azsecure", "graphs"),
            j("azsecure", "reply_graph_report.txt"),
            ("@lines", j("seeds", "candidates_reply_graph.txt")),
        ],
        [j("seeds", "candidates_reply_graph.txt")],
    )
    # variant (a) of the reply graph (V quotes a post of W) from the HTML column of the raw dumps + union (a)+(b)
    # (part 3 §5)
    add(
        "analyze",
        "quote_structure",
        [m("graphs.quote_structure"), j("azsecure"), j("azsecure", "quote_structure.txt")],
    )
    add("analyze", "quote_graph", [m("graphs.quote_graph"), j("azsecure")])
    matches = j("seeds", "persona_matches.csv")
    add(
        "analyze",
        "quote_impact",
        [m("experiments.quote_impact"), db, j("azsecure", "graphs"), matches, j("azsecure", "quote_impact.txt")],
        [matches],
    )
    # time-windowed graphs (for E3/E5): without a window the tool must reproduce every full graph byte for byte
    add(
        "analyze",
        "graph_windows_regression",
        pytest_step("test_time_windows.py", "-k", "on_data", "--azsecure-dir", j("azsecure")),
    )

    def g(forum):
        return j("azsecure", "graphs", f"{forum}_eve_b.csv")

    def gab(forum):
        return j("azsecure", "graphs", f"{forum}_eve_ab.csv")

    edges = j("conti", "conti_edges.csv")
    # --- heavy simulation runs: independent of each other (inputs: graphs, Conti edges, seeds), batch "runs" ---
    synthetic = []  # semi-synthetic injection of a regular group (part 1 §5)
    for run in cfg["synthetic_injection"]:
        name, out = run["name"], j("azsecure", run["name"] + ".csv")
        synthetic.append((name, out))
        add("analyze", name, [m("experiments.synthetic_injection"), g(run["forum"]), out] + run["args"], batch="runs")
    for forum in forums_e6:  # E6 base runs (part 1 §6)
        add(
            "analyze",
            f"e6_{forum}",
            [m("experiments.e6.injection"), g(forum), edges, seeds, roles, j("conti", f"e6_{forum}.csv")],
            [seeds, roles],
            batch="runs",
        )
        # the same E6 with the denser host graph (a)+(b) — cost of the additional quote ties (part 3 §5)
        add(
            "analyze",
            f"e6_{forum}_ab",
            [m("experiments.e6.injection"), gab(forum), edges, seeds, roles, j("conti", f"e6_{forum}_ab.csv")],
            [seeds, roles],
            batch="runs",
        )
    # E6 robustness variants (part 2 §3): activity-matched mapping and position-dependent visibility
    variants = []
    for forum in forums_e6:
        for variant, extra in e6["variants"].items():
            out = j("conti", f"e6_{forum}_{variant}.csv")
            variants.append(out)
            add(
                "analyze",
                f"e6_{forum}_{variant}",
                [m("experiments.e6.injection"), g(forum), edges, seeds, roles, out] + extra,
                [seeds, roles],
                batch="runs",
            )
    # E6 part 2 (label noise) on the input side: a fraction of seeds are wrong labels (part 2 §4)
    noise = []
    for forum in forums_e6:
        for mapping in mappings:
            out = j("conti", f"e6_noise_{forum}_{mapping}.csv")
            noise.append(out)
            add(
                "analyze",
                f"e6_noise_{forum}_{mapping}",
                [m("experiments.e6.seed_noise"), g(forum), edges, seeds, roles, out, e6["seed_noise"]["reps"], mapping],
                [seeds, roles],
                batch="runs",
            )
    # E6 through the evaluation protocol (fold generator + runner; leave-one-actor-out on labelled Conti members)
    pr = e6["protocol"]
    e6p = []
    for forum in forums_e6:
        for mapping in mappings:
            out = j("conti", f"e6p_{forum}_{mapping}.csv")
            e6p.append(out)
            add(
                "analyze",
                f"e6p_{forum}_{mapping}",
                [m("experiments.e6.protocol"), g(forum), forum, edges, seeds, labels[0], out]
                + protocol_args({**pr, "mapping": mapping}),
                [seeds],
                batch="runs",
            )
    # calibration of the conditional against the full permutation test (strong and weak signal)
    for cal in pr["calibration"]:
        add(
            "analyze",
            cal["name"],
            [
                m("experiments.e6.protocol"),
                g(cal["forum"]),
                cal["forum"],
                edges,
                seeds,
                labels[0],
                j("conti", cal["out"] + ".csv"),
            ]
            + protocol_args(cal),
            [seeds],
            batch="runs",
        )
    # --- summaries and analyses of the runs above (fast) ---
    for name, out in synthetic:
        add(
            "analyze",
            name + "_summary",
            [m("experiments.synthetic_injection_summary"), out],
            out=j("azsecure", name + "_summary.txt"),
        )
    for forum in forums_e6:
        for suf in ("", "_ab"):
            add(
                "analyze",
                f"e6_{forum}{suf}_summary",
                [m("experiments.e6.summary"), j("conti", f"e6_{forum}{suf}.csv")],
                out=j("conti", f"e6_{forum}{suf}_summary.txt"),
            )
    add(
        "analyze",
        "e6_ab_comparison",
        [m("experiments.e6.quote_host_comparison")]
        + [
            x
            for fo in forums_e6
            for x in (fo, j("conti", f"e6_{fo}_summary.txt"), j("conti", f"e6_{fo}_ab_summary.txt"))
        ],
        out=j("conti", "e6_ab_comparison.txt"),
    )
    add(
        "analyze",
        "e6_analysis",
        [
            m("experiments.e6.analysis"),
            j("conti", "e6_analysis.txt"),
            j("conti", "e6_rutor.csv"),
            j("conti", "e6_antichat.csv"),
            "--conti",
            edges,
        ],
    )
    add(
        "analyze",
        "e6_robustness",
        [
            m("experiments.e6.robustness"),
            j("conti", "e6_robustness.txt"),
            "--base",
            j("conti", "e6_rutor.csv"),
            j("conti", "e6_antichat.csv"),
            "--variants",
        ]
        + variants,
    )
    add(
        "analyze",
        "e6_seed_noise",
        [m("experiments.e6.seed_noise_analysis"), j("conti", "e6_noise_analysis.txt")] + noise,
    )
    add("analyze", "e6p_summary", [m("experiments.e6.protocol_summary"), j("conti", "e6p_summary.txt")] + e6p)
    # E2b dry run on AZSecure: how many evaluation units (group x forum with >= 2 labelled actors) exist under each
    # label setting; the later variants (December report §3) use the group categories of decision 7, the unit "class"
    # and the reply graphs of all 10 forums as population
    e2b = cfg["e2b"]
    for unit in e2b["units"]:
        name = unit["name"]
        add(
            "analyze",
            f"e2b_units_{name}",
            [m("evaluation.folds"), "--labels", seeds, "--groups", labels[0], "--matches", matches]
            + [x for fo in e2b["forums"][unit["forums"]] for x in ("--population-graph", f"{fo}={g(fo)}")]
            + ["--out", j(f"folds_azsecure_{name}")]
            + unit["args"],
            [seeds, matches],
        )
    return st


# derived files checked by checksum in verify: (key in derived.json, path relative to <data>, hard failure?)
def derived_files(cfg):
    e6 = cfg["e6"]
    forums_e6, mappings = e6["forums"], e6["mappings"]
    out = [
        ("seeds_sha256", ("seeds", "seeds_v0.csv"), False),
        ("conti_edges_sha256", ("conti", "conti_edges.csv"), True),
    ]
    out += [(f"e6_{fo}_sha256", ("conti", f"e6_{fo}.csv"), False) for fo in forums_e6]
    out += [
        (f"e6_{fo}_{va}_sha256", ("conti", f"e6_{fo}_{va}.csv"), False) for fo in forums_e6 for va in e6["variants"]
    ]
    out += [
        (f"e6_noise_{fo}_{m}_sha256", ("conti", f"e6_noise_{fo}_{m}.csv"), False) for fo in forums_e6 for m in mappings
    ]
    out += [(f"e6p_{fo}_{m}_sha256", ("conti", f"e6p_{fo}_{m}.csv"), False) for fo in forums_e6 for m in mappings]
    out += [
        (f"{n}_sha256", ("conti", f"{n}.csv"), False)
        for n in [c["out"] for c in e6["protocol"]["calibration"]] + [f"e6_{fo}_ab" for fo in forums_e6]
    ]
    out += [
        ("l1_candidates_sha256", ("azsecure", "l1_candidates.csv"), False),
        ("ofac_cyber_contacts_sha256", ("ofac", "ofac_cyber_contacts.csv"), False),
        ("contact_matches_sha256", ("azsecure", "contact_matches.csv"), False),
        ("quotes_sha256", ("azsecure", "quotes.csv"), True),
    ]
    return out


def verify(D, cfg):
    bad, warn = 0, 0

    def chk(ok, msg, hard=True):
        nonlocal bad, warn
        print(("OK    " if ok else ("FAIL  " if hard else "WARN  ")) + msg)
        if not ok:
            bad += hard
            warn += not hard

    for name, sub in (
        ("azsecure.csv", lambda r: os.path.join(D, "azsecure", "raw", r["dataset"], r["file"])),
        ("conti.csv", lambda r: os.path.join(D, "conti", "raw", r["file"])),
        ("doj_indictments.csv", lambda r: os.path.join(D, "doj_indictments", r["case"], r["file"])),
    ):
        rows = list(csv.DictReader(open(os.path.join(EXP, name), encoding="utf-8")))
        ok = sum(1 for r in rows if os.path.exists(sub(r)) and sha256_file(sub(r)) == r["sha256"])
        chk(ok == len(rows), f"raw files {name}: {ok}/{len(rows)} sha256 match")
    ofac_man = os.path.join(EXP, "ofac.csv")  # live list (no archived copy): a different download is only a warning
    if os.path.exists(ofac_man):
        rows = list(csv.DictReader(open(ofac_man, encoding="utf-8")))
        paths = [os.path.join(D, "ofac", "raw", r["file"]) for r in rows]
        ok = sum(1 for r, p in zip(rows, paths, strict=True) if os.path.exists(p) and sha256_file(p) == r["sha256"])
        chk(
            ok == len(rows),
            f"raw files ofac.csv: {ok}/{len(rows)} sha256 match"
            + ("" if ok == len(rows) else " (allowed: the OFAC list changes over time; ours is from 2026-12-06)"),
            False,
        )
    exp = json.load(open(os.path.join(EXP, "derived.json"), encoding="utf-8"))
    # label lock (protocol §12): hand-made label tables frozen by checksum — in inputs/ and in the data directory
    lock = exp.get("labels_lock_sha256", {})
    chk(bool(lock), f"label lock: {len(lock)} tables in derived.json")
    for where, folder in (("inputs/", INPUTS), ("<data>/seeds/", os.path.join(D, "seeds"))):
        if not os.path.isdir(folder):
            continue
        wrong = [
            n
            for n, h in sorted(lock.items())
            if not os.path.exists(os.path.join(folder, n)) or sha256_file(os.path.join(folder, n)) != h
        ]
        chk(
            not wrong,
            f"label lock {where}: {len(lock) - len(wrong)}/{len(lock)} tables match"
            + (f"; differ/missing: {wrong}" if wrong else ""),
        )
    if os.path.isdir(INPUTS):
        extra = sorted(set(os.listdir(INPUTS)) - set(lock))
        chk(not extra, "inputs/ has no unlocked tables" + (f"; unlocked: {extra}" if extra else ""))
    # interaction graphs (DP 4.2): deterministic from the raw dumps
    graphs = exp.get("graphs_sha256", {})
    folder_g = os.path.join(D, "azsecure", "graphs")
    if graphs and os.path.isdir(folder_g):
        wrong = [
            n
            for n, h in sorted(graphs.items())
            if not os.path.exists(os.path.join(folder_g, n)) or sha256_file(os.path.join(folder_g, n)) != h
        ]
        chk(
            not wrong,
            f"reply/quote graphs: {len(graphs) - len(wrong)}/{len(graphs)} sha256 match"
            + (f"; differ: {wrong}" if wrong else ""),
        )
    db = os.path.join(D, "azsecure", "azsecure.sqlite")
    if os.path.exists(db):
        con = sqlite3.connect(db)
        n = con.execute("SELECT COUNT(*) FROM posts").fetchone()[0]
        f = con.execute("SELECT COUNT(DISTINCT forum) FROM posts").fetchone()[0]
        chk(
            n == exp["posts"] and f == exp["forums"],
            f"AZSecure corpus: {n} posts in {f} forums (expected {exp['posts']} / {exp['forums']})",
        )
    rep = os.path.join(D, "conti", "conti_structure.txt")
    if os.path.exists(rep):
        t = open(rep, encoding="utf-8").read()
        stages = re.findall(r"paper\s+\d+\s+rebuilt\s+\d+\s+(YES|NO)", t)
        table_no = re.findall(r"^(\w+)\s+[\d.]+\s+[\d.]+\s+NO$", t, re.M)
        chk(
            stages and all(x == "YES" for x in stages),
            f"Conti graph rebuilt from logs: {stages.count('YES')}/{len(stages)} stages match the paper",
        )
        chk(
            table_no == ["diameter"],
            f"Conti graph vs paper Table 1: mismatches {table_no} (only 'diameter' expected: weighted vs unweighted)",
        )
    for key, rel_path, hard in derived_files(cfg):
        path = os.path.join(D, *rel_path)
        if os.path.exists(path) and not exp.get(key):  # lesson: a silently skipped check is not a check
            chk(False, f"{os.path.relpath(path, D)} exists but derived.json has no '{key}'", False)
            continue
        if exp.get(key) and os.path.exists(path):
            same = sha256_file(path) == exp[key]
            chk(
                same,
                f"{os.path.relpath(path, D)} sha256 {'matches' if same else 'differs'}"
                + (
                    ""
                    if hard or same
                    else " (allowed: DOJ API / OFAC list content changes over time; other library versions)"
                ),
                hard,
            )
    for variant, n_exp in sorted(exp.get("e2b_units_azsecure", {}).items()):
        man = os.path.join(D, f"folds_azsecure_{variant}", "manifest.json")
        if os.path.exists(man):
            n = len(json.load(open(man, encoding="utf-8"))["units"])
            chk(n == n_exp, f"E2b units on AZSecure ({variant}): {n} (expected {n_exp})", False)
    print(f"\nverify: {bad} failure(s), {warn} warning(s)")
    return bad == 0


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--data-dir", default="data")
    ap.add_argument("--steps", default="test,download,build,analyze,verify")
    ap.add_argument("--only", help="run a single named step (see --dry-run for names)")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--jobs", type=int, default=1, help="run independent steps (batches) in parallel, N processes")
    ap.add_argument(
        "--config",
        default=CONFIG,
        help="parameters of the steps (default: configs/reproduce.toml; "
        "the published results are checked against this default)",
    )
    a = ap.parse_args()
    cfg = load_config(a.config)
    sys.stdout.reconfigure(line_buffering=True)  # step headers appear in order when output goes to a log file
    D, groups = a.data_dir, a.steps.split(",")
    pyproject = os.path.join(ROOT, "pyproject.toml")
    if not os.path.exists(pyproject):
        sys.exit(f"no pyproject.toml in {ROOT}: run from a checkout of the repository installed with `uv sync`")
    with open(pyproject, "rb") as f:
        meta = tomllib.load(f)
    pins = meta["project"].get("dependencies", []) + meta.get("dependency-groups", {}).get("dev", [])
    req = dict(p.split("==", 1) for p in pins if "==" in p)
    for mod, ver in req.items():
        try:
            v = importlib.metadata.version(
                mod
            )  # version of the installed distribution (not every module has __version__)
            print(f"{'OK  ' if v == ver else 'WARN'} {mod} {v} (tested: {ver})")
        except importlib.metadata.PackageNotFoundError:
            print(f"MISSING {mod} (uv sync)")
    print(f"python {sys.version.split()[0]} (tested: 3.12.7)\n")

    def rel(x):  # no absolute paths (user names) in the output; other drive (e.g. encrypted volume) stays absolute
        try:
            return os.path.relpath(x) if os.path.isabs(x) else x
        except ValueError:
            return x

    def prepare(grp, name, cmd, needs, out):
        """Print the step; return the full command, or None when it is skipped (missing input) or a dry run."""
        shown = []
        for x in cmd:
            if isinstance(x, tuple):
                shown += list(x) if x[0] == "-m" else [f"<NICK@forum list from {os.path.basename(x[1])}>"]
            else:
                shown.append(rel(x))
        print(
            f"[{grp}/{name}] python -I -X utf8 "
            + " ".join(f'"{x}"' if " " in x else x for x in shown)
            + (f" > {out}" if out else "")
        )
        missing = [p for p in needs if not os.path.exists(p)]
        if missing:
            print(
                f"   SKIPPED - missing input: {', '.join(rel(p) for p in missing)} "
                "(see the messages above / docs/reproduction.md)"
            )
            return None
        if a.dry_run:
            return None
        full = [sys.executable, "-I", "-X", "utf8"]
        for x in cmd:
            if isinstance(x, tuple):
                full += list(x) if x[0] == "-m" else nonblank_lines(x[1])
            else:
                full.append(x)
        return full

    def parallel(batch):
        """Run independent steps with at most --jobs processes; the output of each goes to <data>/logs/<step>.log
        (or to its `out` file). After all have finished, stop if any failed."""
        logs = os.path.join(D, "logs")
        os.makedirs(logs, exist_ok=True)
        queue = [(k, prepare(*k[:5])) for k in batch]
        queue = [(k, full) for k, full in queue if full]
        running, failed = [], []
        while queue or running:
            while queue and len(running) < a.jobs:
                (grp, name, cmd, needs, out, _), full = queue.pop(0)
                f = open(out or os.path.join(logs, f"{name}.log"), "w", encoding="utf-8")
                running.append(
                    (
                        name,
                        subprocess.Popen(full, stdout=f, stderr=subprocess.STDOUT if not out else None),
                        f,
                        time.time(),
                    )
                )
            time.sleep(1)
            for b in list(running):
                name, p, f, t0 = b
                if p.poll() is not None:
                    f.close()
                    running.remove(b)
                    print(
                        f"   done [{name}] exit {p.returncode}, {time.time() - t0:.0f} s"
                        + ("" if p.returncode == 0 else f" — see {rel(f.name)}")
                    )
                    if p.returncode != 0:
                        failed.append(name)
        if failed:
            sys.exit(f"steps failed: {', '.join(failed)}")

    steps = [k for k in plan(D, cfg) if (k[1] == a.only if a.only else k[0] in groups)]
    i = 0
    while i < len(steps):
        grp, name, cmd, needs, out, batch = steps[i]
        if cmd == "copy_inputs":
            print(f"[{grp}/{name}] copy inputs/ -> {rel(os.path.join(D, 'seeds'))}")
            if not a.dry_run and copy_inputs(D) != 0:
                sys.exit("step inputs failed: a file in the data directory differs from inputs/ (see WARN above)")
            i += 1
            continue
        if batch and a.jobs > 1:
            n = 1
            while i + n < len(steps) and steps[i + n][5] == batch:
                n += 1
            print(f"== batch '{batch}': {n} independent steps, up to {a.jobs} in parallel")
            parallel(steps[i : i + n])
            i += n
            continue
        full = prepare(grp, name, cmd, needs, out)
        i += 1
        if not full:
            continue
        t0 = time.time()
        if out:
            with open(out, "w", encoding="utf-8") as f:
                r = subprocess.run(full, stdout=f)
        else:
            r = subprocess.run(full)
        print(f"   done [{name}] {time.time() - t0:.0f} s")
        if r.returncode != 0:
            sys.exit(f"step {name} failed (exit {r.returncode})")
    if "verify" in groups and not a.only:
        print("\n== verify")
        sys.exit(0 if a.dry_run or verify(D, cfg) else 1)


if __name__ == "__main__":
    main()
