"""Test darkties.labels.forum_mentions on synthetic press releases (no real data).

Usage:
    uv run pytest tests/test_forum_mentions.py

Checks: a forum name with a domain and a pseudonym in quotes, a release naming only drug markets, no hit inside a
longer word ("xakepokemon", "antichatter"), two hacking forums with a state marker, duplicates across input files,
the report and the CLI. Mutations (no word boundaries, drug-market flag ignored) must be detected.
"""

import json
import re
import subprocess
import sys

import pytest

from darkties.labels import forum_mentions as F

RELEASES = [
    {"uuid": "u1", "date": "0", "title": "a", "url": "u1",
     "body": "<p>He posted on the Antichat.ru forum under the moniker “Zed1”.</p>"},
    {"uuid": "u2", "date": "0", "title": "b", "url": "u2", "body": "Vendor on Silk Road and Wall Street Market."},
    {"uuid": "u3", "date": "0", "title": "c", "url": "u3",
     "body": "Nothing relevant; xakepokemon is not a forum; antichatter neither."},
    {"uuid": "u4", "date": "86400", "title": "d", "url": "u4",
     "body": "Members of DamageLab and exetools, working with the FSB."},
]  # fmt: skip


def check():
    """List of problems of the search on RELEASES (empty = correct)."""
    w = {x["url"]: x for x in F.search(RELEASES)}
    errors = []
    if set(w) != {"u1", "u2", "u4"}:
        errors.append(f"set of hits {sorted(w)}")
    if w.get("u1", {}).get("aliases") != ["Zed1"]:
        errors.append("pseudonym u1")
    if [x.get("drug_markets_only") for x in (w.get("u1", {}), w.get("u2", {}), w.get("u4", {}))] != [
        False,
        True,
        False,
    ]:
        errors.append("drug-market flag")
    if w.get("u4", {}).get("forums") != ["damagelab", "exetools"]:
        errors.append("forums u4")
    if w.get("u4", {}).get("state_markers") != ["FSB"]:
        errors.append("state marker u4")
    if w.get("u4", {}).get("date") != "1970-01-02":
        errors.append("date u4")
    return errors


def test_search():
    assert check() == []


def test_report():
    lines = F.report(4, F.search(RELEASES))
    assert lines[0] == "releases: 4; naming an AZSecure forum: 3 (of which only Silk Road / Wall Street Market: 1)"
    assert lines[1] == "by forum: antichat 1, damagelab 1, exetools 1, silkroad 1, wallstreet 1"
    assert lines[2] == "naming a hacking forum: 2"
    assert not any("[silkroad]" in x or "[wallstreet]" in x for x in lines)  # passages only for hacking forums
    assert any(x.startswith("  [antichat] ...") and "Antichat.ru" in x for x in lines)


def test_cli_deduplicates_files(tmp_path):
    """Two input files with an overlapping release: counted once; the JSON holds the hits."""
    a, b, out = tmp_path / "a.json", tmp_path / "b.json", tmp_path / "sub" / "mentions.json"
    a.write_text(json.dumps(RELEASES[:3]), encoding="utf-8")
    b.write_text(json.dumps(RELEASES[2:]), encoding="utf-8")
    r = subprocess.run(
        [sys.executable, "-I", "-X", "utf8", "-m", "darkties.labels.forum_mentions", "--releases", a, b, "--out", out],
        capture_output=True,
        text=True,
        encoding="utf-8",
    )
    assert r.returncode == 0, r.stderr
    assert r.stdout.startswith("releases: 4; naming an AZSecure forum: 3")
    assert [x["url"] for x in json.loads(out.read_text(encoding="utf-8"))] == ["u1", "u2", "u4"]


def _no_word_boundaries(mp):
    mp.setattr(F, "FORUMS_RE", {k: re.compile(v, re.I) for k, v in F.FORUMS.items()})


def _no_drug_markets(mp):
    mp.setattr(F, "DRUG_MARKETS", set())


MUTATIONS = {"no word boundaries": _no_word_boundaries, "drug-market flag ignored": _no_drug_markets}


@pytest.mark.parametrize("mutation", list(MUTATIONS))
def test_mutation_detected(monkeypatch, mutation):
    """Every mutation must change the result (a test must be able to fail); monkeypatch restores the module."""
    MUTATIONS[mutation](monkeypatch)
    assert check() != []
