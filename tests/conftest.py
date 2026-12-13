"""Shared pytest options and fixtures.

--azsecure-dir <data>/azsecure enables the regression tests that need the real AZSecure data (outside the
repository); without it they are skipped, so `uv run pytest` needs no data.
"""

import os

import pytest


def pytest_addoption(parser):
    parser.addoption(
        "--azsecure-dir",
        default=None,
        help="<data>/azsecure of a reproduction run: enables the regression tests on the real data",
    )


@pytest.fixture
def azsecure_dir(request):
    d = request.config.getoption("--azsecure-dir")
    if d is None:
        pytest.skip("needs --azsecure-dir (real AZSecure data)")
    assert os.path.isdir(d), f"--azsecure-dir {d} is not a directory"
    return d
