"""Smoke tests of the command line (darkties.cli) and of the package layout: every command points to an existing
module, every runnable module has a command, no module does work on import, help and exit codes pass through. Run:
    uv run pytest tests/test_cli.py
"""

import ast
import contextlib
import importlib
import importlib.util
import io
import pkgutil
import sys

import pytest
from typer.testing import CliRunner

import darkties
from darkties import cli

MAPPED = {f"darkties.{m}" for _, cmds in cli.COMMANDS.values() for m in cmds.values()} | {
    f"darkties.{m}" for m in cli.TOP.values()
}
ALL = sorted(m.name for m in pkgutil.walk_packages(darkties.__path__, "darkties."))
runner = CliRunner()


def is_runnable(name):
    """Module with an `if __name__ == "__main__":` block."""
    tree = ast.parse(cli.module_source(name.removeprefix("darkties.")))
    return any(
        isinstance(n, ast.If)
        and isinstance(n.test, ast.Compare)
        and isinstance(n.test.left, ast.Name)
        and n.test.left.id == "__name__"
        for n in tree.body
    )


@pytest.mark.parametrize("module", sorted(MAPPED))
def test_command_module_exists(module):
    assert importlib.util.find_spec(module) is not None, module


def test_every_runnable_module_has_a_command():
    runnable = {m for m in ALL if is_runnable(m)} - {"darkties.cli"}
    assert runnable - MAPPED == set()


@pytest.mark.parametrize("module", ALL)
def test_import_has_no_side_effects(module, monkeypatch):
    monkeypatch.setattr(sys, "argv", ["import-check"])  # a module reading sys.argv on import would fail here
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(buf):
        importlib.import_module(module)
    assert buf.getvalue() == "", f"{module} prints on import"


def test_help_lists_groups():
    r = runner.invoke(cli.app, ["--help"])
    assert r.exit_code == 0
    for group in list(cli.COMMANDS) + list(cli.TOP):
        assert group in r.output


def test_group_help_lists_commands():
    r = runner.invoke(cli.app, ["labels", "--help"])
    assert r.exit_code == 0
    assert "match-seeds" in r.output and "link-accounts" in r.output


def test_help_of_positional_module_is_its_docstring():
    r = runner.invoke(cli.app, ["labels", "match-seeds", "--help"])
    assert r.exit_code == 0
    assert "python -I -X utf8 -m darkties.labels.seed_matching" in r.output


def test_exit_code_passes_through(monkeypatch):
    seen = {}

    def fake_run(cmd):
        seen["cmd"] = cmd

        class Done:
            returncode = 2

        return Done()

    monkeypatch.setattr(cli.subprocess, "run", fake_run)
    r = runner.invoke(cli.app, ["evaluate", "metrics", "--labels", "x.csv", "--k", "10"])
    assert r.exit_code == 2
    assert seen["cmd"][1:] == [
        "-I",
        "-X",
        "utf8",
        "-m",
        "darkties.evaluation.metrics",
        "--labels",
        "x.csv",
        "--k",
        "10",
    ]
