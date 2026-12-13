"""Tests of the step parameters in configs/reproduce.toml (darkties.reproduce.steps and .checks): the default
configuration describes the published runs (every derived file it implies has a checksum in expected/derived.json,
every E2b variant an expected unit count), and the step list is built from the configuration, not from values in the
code. Run:
    uv run pytest tests/test_reproduce_config.py
"""

import copy
import json
import os

import pytest

from darkties.reproduce import steps as R
from darkties.reproduce.checks import derived_files
from darkties.reproduce.config import CONFIG, EXP, load_config


@pytest.fixture
def cfg():
    return load_config(CONFIG)


def published():
    return json.load(open(os.path.join(EXP, "derived.json"), encoding="utf-8"))


def steps(cfg):
    return {name: cmd for _, name, cmd, *_ in R.plan("D", cfg)}


def test_default_config_matches_published_results(cfg):
    exp = published()
    assert [k for k, *_ in derived_files(cfg) if k not in exp] == []
    assert sorted(u["name"] for u in cfg["e2b"]["units"]) == sorted(exp["e2b_units_azsecure"])


def test_step_names_unique(cfg):
    names = [name for _, name, *_ in R.plan("D", cfg)]
    assert len(names) == len(set(names))


def test_plan_follows_config(cfg):
    base = steps(cfg)
    assert base["e6p_rutor_random"][-6:] == ["100", "random", "q1.0,q0.5,q0.2", "whole,rand30", "2000", "0"]
    changed = copy.deepcopy(cfg)
    changed["e6"]["protocol"]["reps"] = "7"
    changed["e6"]["forums"] = ["rutor"]
    changed["e2b"]["units"].append({"name": "extra", "forums": "labelled", "args": ["--unit", "attck"]})
    new = steps(changed)
    assert new["e6p_rutor_random"][-6] == "7"
    assert "e6_antichat" not in new and "e6p_antichat_random" not in new
    assert new["e2b_units_extra"][-2:] == ["--unit", "attck"]


def test_unknown_forum_list_is_an_error(cfg):
    cfg["e2b"]["units"][0]["forums"] = "no-such-list"
    with pytest.raises(KeyError):
        R.plan("D", cfg)
