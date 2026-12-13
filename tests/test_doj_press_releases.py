"""Test the pool building of darkties.acquisition.doj_press_releases without network (fetch and sleep replaced).

Usage:
    uv run pytest tests/test_doj_press_releases.py

Checks: paging until the declared count, duplicates across title words kept once, a warning when the fetched count
differs from the declared one, a page that cannot be fetched stops the run, a sort order of case variants that does
not depend on set order, the word list of the extended pool.
"""

import pytest

from darkties.acquisition import doj_press_releases as D
from darkties.acquisition import doj_press_releases_extended as X


def fake_api(pages):
    """fetch() replacement: pages[word] = list of result lists; the declared count is pages[word]['count']."""

    def fetch(word, page):
        spec = pages[word]
        results = spec["pages"][page] if page < len(spec["pages"]) else []
        return {"results": results, "metadata": {"resultset": {"count": str(spec["count"])}}}

    return fetch


@pytest.fixture(autouse=True)
def no_sleep(monkeypatch):
    monkeypatch.setattr(D.time, "sleep", lambda s: None)


def test_pool_pages_and_duplicates(monkeypatch, capsys):
    monkeypatch.setattr(D, "PAGESIZE", 2)
    pages = {
        "hack": {"count": 3, "pages": [[{"uuid": "a"}, {"uuid": "b"}], [{"uuid": "c"}]]},
        "cyber": {"count": 2, "pages": [[{"uuid": "b"}, {"url": "/d"}]]},
    }
    monkeypatch.setattr(D, "fetch", fake_api(pages))
    pool = D.fetch_pool(["hack", "cyber"])
    assert sorted(pool) == ["/d", "a", "b", "c"]
    out = capsys.readouterr().out
    assert "'hack': API 3, fetched 3 (unique so far: 3)" in out
    assert "'cyber': API 2, fetched 2 (unique so far: 4)" in out
    assert "WARNING" not in out


def test_pool_count_mismatch_warns(monkeypatch, capsys):
    monkeypatch.setattr(D, "PAGESIZE", 2)
    pages = {"hack": {"count": 5, "pages": [[{"uuid": "a"}, {"uuid": "b"}], []]}}  # API stops early
    monkeypatch.setattr(D, "fetch", fake_api(pages))
    D.fetch_pool(["hack"])
    assert "WARNING: fetched 2, the API declares 5" in capsys.readouterr().out


def test_fetch_failure_stops(monkeypatch):
    def broken(*a, **k):
        raise OSError("network down")

    monkeypatch.setattr(D.urllib.request, "urlopen", broken)
    with pytest.raises(RuntimeError, match="could not fetch 'hack' page 0"):
        D.fetch("hack", 0)


def test_caseless_order_is_deterministic():
    """Case variants of one name keep one order whatever the input order (a set's order changes per process)."""
    a = sorted(["Hansa", "alphabay", "HANSA"], key=D.caseless)
    b = sorted(["HANSA", "Hansa", "alphabay"], key=D.caseless)
    assert a == b == ["alphabay", "HANSA", "Hansa"]


def test_extended_words():
    """32 further words, none repeated and none already in the base pool."""
    assert len(X.WORDS) == 32 == len(set(X.WORDS))
    assert not {w.lower() for w in X.WORDS} & {w.lower() for w in D.KEYWORDS}
