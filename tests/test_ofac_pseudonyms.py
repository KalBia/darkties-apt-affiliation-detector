"""Test darkties.labels.ofac_pseudonyms (and the remarks join of darkties.labels.ofac_contacts) on synthetic OFAC
files (no real data).

Usage:
    uv run pytest tests/test_ofac_pseudonyms.py

Checks: only persons of CYBER programs (an entity, a BURMA program and a non-cyber program are skipped); a pseudonym
from ALT.CSV without a comma and from "a.k.a. 'X'" in the remarks, also when SDN_COMMENTS.CSV splits it inside the
word; real names ("SURNAME, Given") never written; a "Linked To:" person replaced by its entry number; seeds left out
case-insensitively; output columns of the seed list. Mutations (a separator in the remarks join, no comma filter,
BURMA not skipped) must be detected.
"""

import csv
import subprocess
import sys

import pytest

from darkties.labels import ofac_contacts as C
from darkties.labels import ofac_pseudonyms as P
from darkties.labels.seeds import FIELDS

E = "-0- "


def sdn(ent, name, kind, program, remarks):
    return [ent, name, kind, program, E, E, E, E, E, E, E, remarks]


SDN = [
    sdn("1", "DOE, John", "individual", "CYBER2", "a.k.a. 'Zed1'; Linked To: EVIL CORP; a.k.a. 'snowsjo"),
    sdn("2", "ROE, Jane", "individual", "CYBER4] [BURMA", "a.k.a. 'burmese1'"),
    sdn("3", "EVIL CORP", "-0- ", "CYBER2", "Linked To: DOE, John."),
    sdn("4", "POE, Max", "individual", "SDGT", "a.k.a. 'notcyber'"),
    sdn("5", "MOE, Ann", "individual", "CYBER2", "Linked To: DOE, John; Linked To: ZSERVERS."),
]
COMMENTS = [["1", "hn'; Email Address x@y.z."]]  # continuation splits the pseudonym "snowsjohn"
ALT = [
    ["1", "11", "a.k.a.", "DOE, Johnny", E],
    ["1", "12", "a.k.a.", "Handle One", E],
    ["5", "13", "a.k.a.", "KnownSeed", E],
    ["5", "14", "a.k.a.", "ann99", E],
]
SEEDS = ["knownseed"]


@pytest.fixture
def raw(tmp_path):
    for name, rows in (("SDN.CSV", SDN), ("SDN_COMMENTS.CSV", COMMENTS), ("ALT.CSV", ALT)):
        with open(tmp_path / name, "w", encoding="utf-8", newline="") as f:
            csv.writer(f).writerows(rows)
    return tmp_path


def check(raw):
    """List of problems (empty = correct)."""
    errors = []
    entries = P.cyber_individuals(str(raw))
    if sorted(entries) != ["1", "5"]:
        errors.append(f"entries {sorted(entries)}")
    rows = P.new_pseudonyms(entries, set(SEEDS))
    got = [(r["nick"], r["actor_id"], r["group"]) for r in rows]
    want = [
        ("Handle One", "ofac_1", "EVIL CORP"),
        ("Zed1", "ofac_1", "EVIL CORP"),
        ("snowsjohn", "ofac_1", "EVIL CORP"),
        ("ann99", "ofac_5", "OFAC SDN 1;ZSERVERS"),
    ]
    if got != want:
        errors.append(f"rows {got}")
    if any("," in r["nick"] or "DOE" in r["group"] for r in rows):
        errors.append("real name written")
    return errors


def test_pseudonyms(raw):
    assert check(raw) == []


def test_remarks_join_keeps_split_words(raw):
    r = C.remarks(str(raw), {"1", "3"})
    assert "a.k.a. 'snowsjohn'; Email Address x@y.z." in r["1"]
    assert r["3"] == "Linked To: DOE, John."


def test_cli(raw, tmp_path):
    seeds, out = tmp_path / "seeds.csv", tmp_path / "out.csv"
    with open(seeds, "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(FIELDS)
        w.writerow(["KNOWNSEED"] + [""] * (len(FIELDS) - 1))
    r = subprocess.run(
        [sys.executable, "-I", "-X", "utf8", "-m", "darkties.labels.ofac_pseudonyms", raw, seeds, out],
        capture_output=True,
        text=True,
        encoding="utf-8",
    )
    assert r.returncode == 0, r.stderr
    assert "CYBER persons: 2; with a pseudonym: 2; pseudonyms not yet seeds: 4 of 2 persons" in r.stdout
    assert "DOE" not in r.stdout
    with open(out, encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    assert list(rows[0]) == FIELDS and len(rows) == 4
    assert {r["group_id"] for r in rows} == {"ofac_evil_corp", "ofac_ofac_sdn_1_zservers"}


def _separator(mp):
    def joined(folder, ents):
        return {k: v.replace("snowsjohn", "snowsjo hn") for k, v in C.remarks(folder, ents).items()}

    mp.setattr(P, "remarks", joined)


def _no_comma_filter(mp):
    real = P.cyber_individuals

    def unfiltered(folder):
        entries = real(folder)
        entries["1"]["aka"].add("DOE, Johnny")
        return entries

    mp.setattr(P, "cyber_individuals", unfiltered)


def _burma_kept(mp):
    real = P.read_rows

    def rows(path):
        for r in real(path):
            yield [r[0], r[1], r[2], r[3].replace("BURMA", "OTHER")] + r[4:] if path.endswith("SDN.CSV") else r

    mp.setattr(P, "read_rows", rows)


MUTATIONS = {"separator in join": _separator, "no comma filter": _no_comma_filter, "BURMA kept": _burma_kept}


@pytest.mark.parametrize("mutation", list(MUTATIONS))
def test_mutation_detected(raw, monkeypatch, mutation):
    """Every mutation must change the result (a test must be able to fail); monkeypatch restores the module."""
    MUTATIONS[mutation](monkeypatch)
    assert check(raw) != []
