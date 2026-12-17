"""Tests of darkties.labels.seeds (validation of the three label tables + seed-list build) on synthetic tables. Run:
    uv run pytest tests/test_seeds.py

Checks: a valid build (source string with page/channel, the automatic Infraud/GozNym single-word pseudonyms, BOM
tolerance); every validation error -> exit 2 and nothing written (wrong columns, repeated ids, unknown links, bad
enum values, missing document/date, repeated alias per group, actor without alias, a surname from the check list,
the AUTO group missing from the tables). Mutations of the allowed-value sets must be detected (a test must be able
to fail).
"""

import contextlib
import csv
import io
import json
import os
import sys
import tempfile

import pytest

from darkties.labels import seeds as S

GROUPS = [
    ("G1", "Conti", "mixed", "apt", "G0102", ""),
    ("infraud", "Infraud", "financial", "outside", "", ""),
    ("goznym", "GozNym", "financial", "collaboration", "", ""),
]
ACTORS = [("a1", "leader of G1", "indictment X"), ("a2", "member", "complaint Y")]
ALIASES = [
    ("Nick1", "a1", "G1", "L3", "gold", "forum", "indictment X", "3", "2023-09-07", ""),
    ("nick2", "a2", "G1", "L2", "silver", "", "complaint Y", "", "2022-03-01", ""),
]
DOJ = [
    {
        "title": "Thirty-six Defendants Charged in Global Fraud Scheme",
        "aliases": ["InfraudNick", "First Last", "infraudnick;"],
    }
]


def write_tables(folder, groups=GROUPS, actors=ACTORS, aliases=ALIASES, bom=False, surname=None):
    def w(name, fields, rows, encoding):
        with open(os.path.join(folder, name), "w", encoding=encoding, newline="") as f:
            wr = csv.writer(f)
            wr.writerow(fields)
            wr.writerows(rows)

    w("labels_groups.csv", S.COLUMNS["labels_groups.csv"], groups, "utf-8-sig" if bom else "utf-8")
    w("labels_actors.csv", S.COLUMNS["labels_actors.csv"], actors, "utf-8")
    w("labels_aliases.csv", S.COLUMNS["labels_aliases.csv"], aliases, "utf-8")
    if surname:
        with open(os.path.join(folder, "surname_check.txt"), "w", encoding="utf-8") as f:
            f.write(surname + "\n")


def run(folder, out, doj=DOJ):
    src_json = os.path.join(folder, "doj.json")
    with open(src_json, "w", encoding="utf-8") as f:
        json.dump(doj, f)
    old = sys.argv
    sys.argv = ["seeds", src_json, folder, out]
    buf = io.StringIO()
    try:
        with contextlib.redirect_stdout(buf):
            S.main()
        rc = 0
    except SystemExit as e:
        rc = e.code
    finally:
        sys.argv = old
    return rc, buf.getvalue()


def check_seeds(folder):
    errors = []
    write_tables(folder)
    out = os.path.join(folder, "seeds_v0.csv")
    rc, log = run(folder, out)
    if rc != 0:
        return [f"valid build exited {rc}: {log}"]
    rows = list(csv.DictReader(open(out, encoding="utf-8")))
    if len(rows) != 3:  # 2 hand-made + InfraudNick (the multi-word and the duplicate AUTO aliases are skipped)
        errors.append(f"rows: {len(rows)}")
    r0 = rows[0]
    if r0["source"] != "indictment X p. 3; forum" or r0["group"] != "Conti" or r0["group_type"] != "mixed":
        errors.append(f"row0: {r0}")
    if rows[1]["source"] != "complaint Y":
        errors.append(f"row1 source: {rows[1]['source']}")
    auto = rows[2]
    want = ("InfraudNick", "Infraud", "L3", "gold", "infraud_infraudnick", "2018-02-07")
    got = (auto["nick"], auto["group"], auto["level"], auto["tier"], auto["actor_id"], auto["public_date"])
    if got != want:
        errors.append(f"auto row: {got} != {want}")
    d2 = os.path.join(folder, "bom")
    os.makedirs(d2)
    write_tables(d2, bom=True)
    rc, _ = run(d2, os.path.join(d2, "out.csv"))
    if rc != 0:
        errors.append("BOM rejected")
    return errors


def check_errors(folder):
    errors = []
    alias = ALIASES[0]
    cases = {
        "repeated group_id": {"groups": GROUPS + [("G1", "Conti2", "mixed", "apt", "", "")]},
        "repeated actor_id": {"actors": ACTORS + [("a1", "dup", "")]},
        "bad type": {"groups": [("G1", "Conti", "mafia", "apt", "G0102", "")] + GROUPS[1:]},
        "bad category": {"groups": [("G1", "Conti", "mixed", "weird", "G0102", "")] + GROUPS[1:]},
        "unknown actor_id": {"aliases": [alias[:1] + ("aX",) + alias[2:]]},
        "unknown group_id": {"aliases": [alias[:2] + ("GX",) + alias[3:]]},
        "bad level": {"aliases": [alias[:3] + ("L4",) + alias[4:]]},
        "bad tier": {"aliases": [alias[:4] + ("platinum",) + alias[5:]]},
        "missing document": {"aliases": [alias[:6] + ("",) + alias[7:]]},
        "repeated alias": {"aliases": ALIASES + [("NICK1", "a2", "G1", "L3", "gold", "", "doc", "", "2020-01-01", "")]},
        "actor without alias": {"actors": ACTORS + [("a3", "no aliases", "")]},
        "surname in description": {"actors": [("a1", "John Smith", "indictment X"), ACTORS[1]], "surname": "Smith"},
        "auto group missing": {"groups": [GROUPS[0], GROUPS[2]]},
    }
    for name, kw in cases.items():
        d = os.path.join(folder, name.replace(" ", "_"))
        os.makedirs(d)
        write_tables(d, **kw)
        out = os.path.join(d, "out.csv")
        rc, log = run(d, out)
        if rc != 2 or os.path.exists(out):
            errors.append(f"{name}: rc={rc} written={os.path.exists(out)} log={log!r}")
    # wrong columns: header without the last column
    d = os.path.join(folder, "bad_columns")
    os.makedirs(d)
    write_tables(d)
    with open(os.path.join(d, "labels_aliases.csv"), "w", encoding="utf-8", newline="") as f:
        wr = csv.writer(f)
        wr.writerow(S.COLUMNS["labels_aliases.csv"][:-1])
        wr.writerows([r[:-1] for r in ALIASES])
    out = os.path.join(d, "out.csv")
    rc, log = run(d, out)
    if rc != 2 or os.path.exists(out) or "columns" not in log:
        errors.append(f"bad columns: rc={rc} log={log!r}")
    return errors


def test_seeds():
    with tempfile.TemporaryDirectory() as folder:
        assert check_seeds(folder) == []
    with tempfile.TemporaryDirectory() as folder:
        assert check_errors(folder) == []


MUTATIONS = {
    "levels without L3": lambda mp: mp.setattr(S, "LEVELS", {"L1", "L2"}),
    "categories without outside": lambda mp: mp.setattr(S, "CATEGORIES", {"apt", "collaboration"}),
    "tiers without gold": lambda mp: mp.setattr(S, "TIERS", {"silver", "bronze"}),
}


@pytest.mark.parametrize("mutation", list(MUTATIONS))
def test_mutation_detected(monkeypatch, mutation):
    """Every mutation must make the valid build fail validation (a test must be able to fail)."""
    MUTATIONS[mutation](monkeypatch)
    with tempfile.TemporaryDirectory() as folder:
        assert check_seeds(folder) != []
