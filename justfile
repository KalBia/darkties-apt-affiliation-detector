# Shortcuts for the usual commands of the project (https://just.systems): `just --list` shows them.
# Every recipe is a plain command that can also be typed by hand; nothing here changes how results are computed.

set windows-shell := ["powershell.exe", "-NoLogo", "-NoProfile", "-Command"]

# list the recipes
default:
    @just --list

# install the package, the pinned dependencies and the `darkties` command into .venv/
sync:
    uv sync

# unit tests (synthetic data, no download)
test *args:
    uv run pytest {{args}}

# regression test of the time-window graphs on real data, e.g. `just test-data data/azsecure`
test-data azsecure="data/azsecure":
    uv run pytest tests/test_time_windows.py -k on_data --azsecure-dir {{azsecure}}

# lint (ruff rules from pyproject.toml) and a check that the code is formatted
lint:
    uv run ruff check src tests
    uv run ruff format --check src tests

# format the code with ruff
format:
    uv run ruff format src tests

# lint + tests, the same as CI (.github/workflows/ci.yml): run before a commit
check: lint test

# full reproduction from an empty data directory, e.g. `just reproduce data 8` (8 parallel simulation runs)
reproduce data="data" jobs="1":
    uv run python -I -X utf8 -m darkties.reproduce --data-dir {{data}} --jobs {{jobs}}

# only the checks against the published checksums and numbers (expected/)
verify data="data":
    uv run python -I -X utf8 -m darkties.reproduce --data-dir {{data}} --steps verify

# print every reproduction step, run nothing
dry-run data="data":
    uv run python -I -X utf8 -m darkties.reproduce --data-dir {{data}} --dry-run
