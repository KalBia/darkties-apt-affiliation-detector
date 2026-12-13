# Contributing to DarkTies

How we work on this repository. The code overview is in [`src/darkties/README.md`](src/darkties/README.md); data
handling and every reproduction step are in [`docs/reproduction.md`](docs/reproduction.md).

## Setup

```bash
uv sync           # .venv/ with the package, the exact dependency versions from uv.lock and the `darkties` command
just check        # lint, formatting check and unit tests — the same as CI
```

[uv](https://docs.astral.sh/uv/) installs Python 3.12 if it is missing. [just](https://just.systems) is optional:
every recipe in the `justfile` is a plain command that can be typed by hand.

## Branches, commits, pull requests

- One change per branch, merged into `main` through a pull request. Work that builds on a pull request that is not
  merged yet goes into a pull request against that branch.
- Commit messages follow [Conventional Commits](https://www.conventionalcommits.org): `feat`, `fix`, `refactor`,
  `test`, `docs`, `ci`, `build`, `style`, optionally with the package as scope (`refactor(ranking): …`). One topic per
  commit, so that a reviewer can read the pull request commit by commit.
- The pull request description follows the template: what changed, where to start reading, which decisions the team
  has to take, and the checks below.
- CI (`.github/workflows/ci.yml`) runs `uv sync --locked`, `ruff check`, `ruff format --check` and `pytest` on Linux
  and Windows for every pull request.

## Before opening a pull request

1. `just check` passes.
2. **Results.** If the change can affect a result (any module that writes a file the `verify` step checks), rerun
   the affected steps — or the full reproduction from an empty data directory — and run
   `uv run darkties reproduce --data-dir <data> --steps verify`. Unchanged results: say so in the pull request. Changed
   results: explain why, and update `expected/derived.json` in the same pull request with
   `uv run darkties expected --data-dir <data>` after a full run (the values are generated, never typed by hand; the
   command stops if a result file is missing; `--dry-run` shows the changes first).
3. **Labels.** A change in `inputs/` means re-locking in the same commit: `uv run darkties expected --labels-only`
   writes the new checksums to `expected/derived.json`; copy the changed files into `<data>/seeds/` too (the
   reproduction never overwrites them) and give the reason in the commit message
   ([evaluation protocol §3.5](docs/evaluation_protocol.md)). After the protocol is frozen (v1), every change also
   needs an entry in the deviation log (§13).
4. **Dependencies** are pinned exactly in `pyproject.toml` because the checksums in `expected/` depend on the library
   versions. Changing a version means `uv lock`, a rerun and `verify`.

## Code conventions

- Everything in the repository is in English: code, comments, messages, file names, column names and values.
- `ruff` with line length 120 and the rules E, F, I, B, UP (`pyproject.toml`); `just format` formats the code.
- A runnable module has a `main()`, documents its usage at the top of the file and gets an entry in `COMMANDS` of
  `src/darkties/cli.py` (`tests/test_cli.py` fails otherwise). Data locations come from arguments, never from paths
  written into the module.
- Every source of randomness has a fixed seed, so a rerun gives identical files.
- Tests go to `tests/` and run on synthetic data, without downloads. A new test has to be seen failing once: run it
  against a deliberately broken input or a mutated line of the code and check that it catches the error.
- Choices without a literature source are marked as such in the module and listed in the report that uses them.
- A new ranking method: [`src/darkties/ranking/README.md`](src/darkties/ranking/README.md).

## Data

- **Never commit data.** The data directory stays outside version control (`data/` is git-ignored; never
  `git add -f` it); we keep it in an encrypted container.
- **No forum post or chat content** anywhere in the repository: not in code, tests, fixtures, logs, issues or
  pull request descriptions. Handles, identifiers, dates, counts and the hand-made candidate lists are fine.
- Modules print and write only handles, identifiers, dates and counts. A new script that searches post content
  prints matches with their metadata, never text fragments.
- Do not send post or chat content to external LLM APIs (pending the supervisor's decision on data-use terms).
- Never execute anything from the data; run modules in isolated mode (`python -I`, as `darkties` does).
