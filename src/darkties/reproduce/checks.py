"""Step group "verify": the data directory against the published checksums and key numbers in expected/."""

import csv
import json
import os
import re
import sqlite3

from darkties.common.io import sha256_file
from darkties.reproduce.config import EXP, INPUTS


def derived_files(cfg):
    """Derived files checked by checksum: (key in derived.json, path relative to <data>, hard failure?)."""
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


class Report:
    """Prints one line per check and counts failures (hard) and warnings (soft)."""

    def __init__(self):
        self.bad = self.warn = 0

    def __call__(self, ok, msg, hard=True):
        print(("OK    " if ok else ("FAIL  " if hard else "WARN  ")) + msg)
        if not ok:
            self.bad += hard
            self.warn += not hard


def verify(D, cfg):
    """Run every check; prints the summary line and returns True when there is no hard failure."""
    chk = Report()
    raw_files(D, chk)
    exp = json.load(open(os.path.join(EXP, "derived.json"), encoding="utf-8"))
    label_lock(D, chk, exp)
    graphs(D, chk, exp)
    corpus(D, chk, exp)
    conti_structure(D, chk)
    derived(D, chk, exp, cfg)
    e2b_unit_counts(D, chk, exp)
    print(f"\nverify: {chk.bad} failure(s), {chk.warn} warning(s)")
    return chk.bad == 0


def raw_files(D, chk):
    """Downloaded raw files against the manifests in expected/ (the live OFAC list only warns)."""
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


def label_lock(D, chk, exp):
    """Label lock (protocol §12): hand-made label tables frozen by checksum — in inputs/ and in the data directory."""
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


def graphs(D, chk, exp):
    """Interaction graphs (DP 4.2): deterministic from the raw dumps."""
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


def corpus(D, chk, exp):
    """Post and forum counts of the AZSecure database."""
    db = os.path.join(D, "azsecure", "azsecure.sqlite")
    if os.path.exists(db):
        con = sqlite3.connect(db)
        n = con.execute("SELECT COUNT(*) FROM posts").fetchone()[0]
        f = con.execute("SELECT COUNT(DISTINCT forum) FROM posts").fetchone()[0]
        chk(
            n == exp["posts"] and f == exp["forums"],
            f"AZSecure corpus: {n} posts in {f} forums (expected {exp['posts']} / {exp['forums']})",
        )


def conti_structure(D, chk):
    """Conti graph rebuilt from the logs against the paper (stages and Table 1)."""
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


def derived(D, chk, exp, cfg):
    """Derived files by checksum (derived_files); a file present without a published checksum is a warning."""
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


def e2b_unit_counts(D, chk, exp):
    """Number of E2b evaluation units per label setting (manifest of the fold generator)."""
    for variant, n_exp in sorted(exp.get("e2b_units_azsecure", {}).items()):
        man = os.path.join(D, f"folds_azsecure_{variant}", "manifest.json")
        if os.path.exists(man):
            n = len(json.load(open(man, encoding="utf-8"))["units"])
            chk(n == n_exp, f"E2b units on AZSecure ({variant}): {n} (expected {n_exp})", False)
