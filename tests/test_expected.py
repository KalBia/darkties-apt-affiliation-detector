"""Test darkties.expected (writer of expected/derived.json) on a synthetic data directory (no real data).

Usage:
    uv run pytest tests/test_expected.py

Checks: from a complete data directory every key of the published derived.json is written (no key that verify
checks is forgotten) with the checksums of the files; a missing file stops the run and writes nothing, or keeps the
current value with --keep-missing; --labels-only changes only the label lock; --dry-run writes nothing. Mutation
(a derived file dropped from the list) must be detected.
"""

import json
import os
import sqlite3

import pytest

from darkties import expected as E
from darkties.common.io import sha256_file
from darkties.reproduce.config import CONFIG, load_config

CFG = load_config(CONFIG)
with open(E.DERIVED, encoding="utf-8") as _f:
    CURRENT = json.load(_f)


@pytest.fixture
def data(tmp_path):
    """Data directory with every file the writer reads (dummy contents)."""
    D = tmp_path / "data"
    (D / "azsecure" / "graphs").mkdir(parents=True)
    con = sqlite3.connect(D / "azsecure" / "azsecure.sqlite")
    con.execute("CREATE TABLE posts (forum TEXT)")
    con.executemany("INSERT INTO posts VALUES (?)", [("a",), ("a",), ("b",)])
    con.commit()
    con.close()
    for key, rel, _ in E.derived_files(CFG):
        (D / os.path.join(*rel)).parent.mkdir(parents=True, exist_ok=True)
        (D / os.path.join(*rel)).write_text(key, encoding="utf-8")
    for name in ("antichat_eve_b.csv", "rutor_eve_ab.csv"):
        (D / "azsecure" / "graphs" / name).write_text(name, encoding="utf-8")
    for i, unit in enumerate(CFG["e2b"]["units"]):
        (D / f"folds_azsecure_{unit['name']}").mkdir()
        (D / f"folds_azsecure_{unit['name']}" / "manifest.json").write_text(
            json.dumps({"units": [f"u{j}" for j in range(i)]}), encoding="utf-8"
        )
    return D


def test_full_writes_every_key(data, tmp_path):
    out = tmp_path / "derived.json"
    E.main(["--data-dir", str(data), "--out", str(out)])
    new = json.loads(out.read_text(encoding="utf-8"))
    assert set(new) == set(CURRENT)  # nothing that verify checks is forgotten
    assert set(new["e2b_units_azsecure"]) == set(CURRENT["e2b_units_azsecure"])
    assert (new["posts"], new["forums"]) == (3, 2)
    key, rel, _ = E.derived_files(CFG)[0]
    assert new[key] == sha256_file(data / os.path.join(*rel))
    assert sorted(new["graphs_sha256"]) == ["antichat_eve_b.csv", "rutor_eve_ab.csv"]
    assert list(new["e2b_units_azsecure"].values()) == list(range(len(CFG["e2b"]["units"])))
    assert new["labels_lock_sha256"] == E.label_lock()


def test_missing_file_stops_or_is_kept(data, tmp_path):
    key, rel, _ = E.derived_files(CFG)[-1]
    os.remove(data / os.path.join(*rel))
    out = tmp_path / "derived.json"
    with pytest.raises(SystemExit, match="1 file"):
        E.main(["--data-dir", str(data), "--out", str(out)])
    assert not out.exists()
    E.main(["--data-dir", str(data), "--out", str(out), "--keep-missing"])
    assert json.loads(out.read_text(encoding="utf-8"))[key] == CURRENT[key]


def test_labels_only_changes_only_the_lock(tmp_path, monkeypatch):
    inputs = tmp_path / "inputs"
    inputs.mkdir()
    (inputs / "labels_groups.csv").write_text("group_id\nx\n", encoding="utf-8")
    monkeypatch.setattr(E, "INPUTS", str(inputs))
    out = tmp_path / "derived.json"
    E.main(["--labels-only", "--out", str(out), "--dry-run"])
    assert not out.exists()
    E.main(["--labels-only", "--out", str(out)])
    new = json.loads(out.read_text(encoding="utf-8"))
    assert new["labels_lock_sha256"] == {"labels_groups.csv": sha256_file(inputs / "labels_groups.csv")}
    assert {k: v for k, v in new.items() if k != "labels_lock_sha256"} == {
        k: v for k, v in CURRENT.items() if k != "labels_lock_sha256"
    }


def test_published_lock_matches_inputs():
    """The committed lock equals the repository's inputs/ (what verify also checks)."""
    assert E.label_lock() == CURRENT["labels_lock_sha256"]


def test_mutation_detected(data, tmp_path, monkeypatch):
    """A derived file dropped from the list must be noticed (a test must be able to fail)."""
    real = E.derived_files
    monkeypatch.setattr(E, "derived_files", lambda cfg: real(cfg)[1:])
    out = tmp_path / "derived.json"
    E.main(["--data-dir", str(data), "--out", str(out)])
    assert set(json.loads(out.read_text(encoding="utf-8"))) != set(CURRENT)
