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
docs/feasibility_tests_2026-12.md (part 3); protocol: docs/evaluation_protocol.md. The list of steps is in
darkties.reproduce.steps, the checks of verify in darkties.reproduce.checks.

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
import importlib.metadata
import os
import subprocess
import sys
import time
import tomllib

from darkties.reproduce.checks import verify
from darkties.reproduce.config import CONFIG, ROOT, load_config
from darkties.reproduce.steps import copy_inputs, plan


def nonblank_lines(path):
    """Non-empty lines of a text file without line endings (argument lists stored in files)."""
    return [x.rstrip("\r\n") for x in open(path, encoding="utf-8") if x.strip()]


def rel(x):
    """No absolute paths (user names) in the output; another drive (e.g. an encrypted volume) stays absolute."""
    try:
        return os.path.relpath(x) if os.path.isabs(x) else x
    except ValueError:
        return x


def check_versions():
    """Installed versions of the pinned dependencies against pyproject.toml (warnings only)."""
    pyproject = os.path.join(ROOT, "pyproject.toml")
    if not os.path.exists(pyproject):
        sys.exit(f"no pyproject.toml in {ROOT}: run from a checkout of the repository installed with `uv sync`")
    with open(pyproject, "rb") as f:
        meta = tomllib.load(f)
    pins = meta["project"].get("dependencies", []) + meta.get("dependency-groups", {}).get("dev", [])
    req = dict(p.split("==", 1) for p in pins if "==" in p)
    for mod, ver in req.items():
        try:
            v = importlib.metadata.version(mod)  # version of the installed distribution (not every module has one)
            print(f"{'OK  ' if v == ver else 'WARN'} {mod} {v} (tested: {ver})")
        except importlib.metadata.PackageNotFoundError:
            print(f"MISSING {mod} (uv sync)")
    print(f"python {sys.version.split()[0]} (tested: 3.12.7)\n")


def prepare(grp, name, cmd, needs, out, dry_run):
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
    if dry_run:
        return None
    full = [sys.executable, "-I", "-X", "utf8"]
    for x in cmd:
        if isinstance(x, tuple):
            full += list(x) if x[0] == "-m" else nonblank_lines(x[1])
        else:
            full.append(x)
    return full


def run_batch(batch, D, jobs, dry_run):
    """Run independent steps with at most `jobs` processes; the output of each goes to <data>/logs/<step>.log
    (or to its `out` file). After all have finished, stop if any failed."""
    logs = os.path.join(D, "logs")
    os.makedirs(logs, exist_ok=True)
    queue = [(k, prepare(*k[:5], dry_run)) for k in batch]
    queue = [(k, full) for k, full in queue if full]
    running, failed = [], []
    while queue or running:
        while queue and len(running) < jobs:
            (_, name, _, _, out, _), full = queue.pop(0)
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


def run_step(step, D, dry_run):
    """Run one step in the foreground; stop the whole run if it fails."""
    grp, name, cmd, needs, out, _ = step
    if cmd == "copy_inputs":
        print(f"[{grp}/{name}] copy inputs/ -> {rel(os.path.join(D, 'seeds'))}")
        if not dry_run and copy_inputs(D) != 0:
            sys.exit("step inputs failed: a file in the data directory differs from inputs/ (see WARN above)")
        return
    full = prepare(grp, name, cmd, needs, out, dry_run)
    if not full:
        return
    t0 = time.time()
    if out:
        with open(out, "w", encoding="utf-8") as f:
            r = subprocess.run(full, stdout=f)
    else:
        r = subprocess.run(full)
    print(f"   done [{name}] {time.time() - t0:.0f} s")
    if r.returncode != 0:
        sys.exit(f"step {name} failed (exit {r.returncode})")


def main():
    ap = argparse.ArgumentParser(
        prog="python -m darkties.reproduce",
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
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
    check_versions()
    steps = [k for k in plan(D, cfg) if (k[1] == a.only if a.only else k[0] in groups)]
    i = 0
    while i < len(steps):
        batch = steps[i][5]
        n = 1
        if batch and a.jobs > 1:
            while i + n < len(steps) and steps[i + n][5] == batch:
                n += 1
            print(f"== batch '{batch}': {n} independent steps, up to {a.jobs} in parallel")
            run_batch(steps[i : i + n], D, a.jobs, a.dry_run)
        else:
            run_step(steps[i], D, a.dry_run)
        i += n
    if "verify" in groups and not a.only:
        print("\n== verify")
        sys.exit(0 if a.dry_run or verify(D, cfg) else 1)


if __name__ == "__main__":
    main()
