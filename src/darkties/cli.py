"""Command line of DarkTies: `darkties <group> <command> [arguments of the module]`.

Each command runs one module of the package as `python -I -X utf8 -m darkties.<module> <arguments>` in a separate
process (isolated mode: downloaded data cannot shadow modules), so the module's own argument handling stays the single
source of options; the exit code is passed through. `darkties <group> <command> --help` shows the module's options
(argparse modules) or its docstring (modules with positional arguments only). Examples:
    uv run darkties --help
    uv run darkties labels --help
    uv run darkties rank baselines --folds data/folds --graph antichat=data/azsecure/graphs/antichat_eve_b.csv \
        --out data/rankings
    uv run darkties reproduce --data-dir data --dry-run
"""

import ast
import importlib.util
import subprocess
import sys

import typer
from rich.markup import escape

# group -> {command: module under darkties.}; command names describe the action, module names the content
COMMANDS = {
    "acquire": (
        "Download the raw data (each file checked by sha256, stored read-only).",
        {
            "azsecure": "acquisition.azsecure",
            "conti": "acquisition.conti",
            "doj-press-releases": "acquisition.doj_press_releases",
            "doj-press-releases-extended": "acquisition.doj_press_releases_extended",
            "doj-indictments": "acquisition.doj_indictments",
            "ofac": "acquisition.ofac",
            "verify-copies": "acquisition.verify_copies",
        },
    ),
    "corpus": (
        "Build the AZSecure corpus database.",
        {
            "build": "corpus.azsecure_sqlite",
            "dates": "corpus.dates",
        },
    ),
    "labels": (
        "Seed list, seed matching, account linking, contact identifiers and forum names in documents.",
        {
            "seeds": "labels.seeds",
            "match-seeds": "labels.seed_matching",
            "candidate-metadata": "labels.candidate_metadata",
            "link-accounts": "labels.account_linking",
            "profile-contacts": "labels.profile_contacts",
            "ofac-contacts": "labels.ofac_contacts",
            "ofac-pseudonyms": "labels.ofac_pseudonyms",
            "search-contacts": "labels.contact_search",
            "conti-nicks": "labels.conti_nicks",
            "forum-mentions": "labels.forum_mentions",
        },
    ),
    "graphs": (
        "Interaction graphs of the forums and of the Conti group.",
        {
            "reply": "graphs.reply_graph",
            "quotes": "graphs.quote_graph",
            "quote-structure": "graphs.quote_structure",
            "time-windows": "graphs.time_windows",
            "thread-profile": "graphs.thread_profile",
            "conti": "graphs.conti_graph",
        },
    ),
    "rank": (
        "Rank personas from the seeds of every fold.",
        {
            "baselines": "ranking.baselines",
        },
    ),
    "evaluate": (
        "Evaluation protocol: folds, metrics, runner.",
        {
            "folds": "evaluation.folds",
            "metrics": "evaluation.metrics",
            "run": "evaluation.runner",
        },
    ),
    "experiments": (
        "Semi-synthetic injection tests (synthetic group, Conti structure in a forum graph).",
        {
            "synthetic-injection": "experiments.synthetic_injection",
            "synthetic-injection-summary": "experiments.synthetic_injection_summary",
            "quote-impact": "experiments.quote_impact",
            "e6-injection": "experiments.e6.injection",
            "e6-summary": "experiments.e6.summary",
            "e6-quote-host": "experiments.e6.quote_host_comparison",
            "e6-analysis": "experiments.e6.analysis",
            "e6-robustness": "experiments.e6.robustness",
            "e6-seed-noise": "experiments.e6.seed_noise",
            "e6-seed-noise-analysis": "experiments.e6.seed_noise_analysis",
            "e6-protocol": "experiments.e6.protocol",
            "e6-protocol-summary": "experiments.e6.protocol_summary",
        },
    ),
}
TOP = {"reproduce": "reproduce.__main__", "expected": "expected"}  # commands without a group
FORWARD = {"allow_extra_args": True, "ignore_unknown_options": True, "help_option_names": []}


def module_source(module):
    """Source of darkties.<module>, read without importing (and so without running) it."""
    spec = importlib.util.find_spec(f"darkties.{module}")
    if spec is None or not spec.origin:
        raise LookupError(f"no module darkties.{module}")
    with open(spec.origin, encoding="utf-8") as f:
        return f.read()


def module_doc(module):
    return ast.get_docstring(ast.parse(module_source(module))) or ""


def summary(module):
    """First paragraph of the module docstring, as one line (help text of the command)."""
    return " ".join(module_doc(module).split("\n\n")[0].split())


def uses_argparse(module):
    for node in ast.walk(ast.parse(module_source(module))):
        if isinstance(node, ast.Import) and any(a.name == "argparse" for a in node.names):
            return True
        if isinstance(node, ast.ImportFrom) and node.module == "argparse":
            return True
    return False


def forward(module, args):
    """Run darkties.<module> with `args`; returns its exit code. Help of a module without argparse = its docstring."""
    if args[:1] in (["-h"], ["--help"]) and not uses_argparse(module):
        typer.echo(module_doc(module))
        return 0
    return subprocess.run([sys.executable, "-I", "-X", "utf8", "-m", f"darkties.{module}", *args]).returncode


def _add(app, name, module):
    def run(ctx: typer.Context):
        raise typer.Exit(forward(module, ctx.args))

    app.command(name, help=escape(summary(module)), context_settings=FORWARD, add_help_option=False)(run)


# escape(): help texts are plain text; Rich would read "[arguments]" or "[Prediction]" as markup and drop it
app = typer.Typer(help=escape(__doc__.split("\n")[0]), no_args_is_help=True, add_completion=False)
for _group, (_help, _commands) in COMMANDS.items():
    _sub = typer.Typer(help=escape(_help), no_args_is_help=True)
    for _name, _module in _commands.items():
        _add(_sub, _name, _module)
    app.add_typer(_sub, name=_group)
for _name, _module in TOP.items():
    _add(app, _name, _module)


if __name__ == "__main__":
    app()
