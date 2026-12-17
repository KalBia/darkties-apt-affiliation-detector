"""Paths of the repository used by the reproduction driver and the step parameters (configs/reproduce.toml)."""

import os
import tomllib

# src/darkties/reproduce -> repository root
ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", ".."))
EXP = os.path.join(ROOT, "expected")
INPUTS = os.path.join(ROOT, "inputs")
TESTS = os.path.join(ROOT, "tests")
CONFIG = os.path.join(ROOT, "configs", "reproduce.toml")


def load_config(path):
    """Experimental parameters of the steps (configs/reproduce.toml): forums, repetitions, variants, E2b units."""
    with open(path, "rb") as f:
        return tomllib.load(f)
