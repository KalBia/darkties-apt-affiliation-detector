"""Tests of the shared helpers (darkties.common): Holm adjustment, file checksum, error exit, download retries.
No network: urlopen and sleep are replaced by fakes. Run:
    uv run pytest tests/test_common.py
"""

import hashlib
import io
import urllib.request

import pytest

from darkties.common import download
from darkties.common.io import fail, sha256_file
from darkties.common.stats import holm


def test_holm_known_values():
    # m = 4: sorted p 0.01, 0.03, 0.04, 0.2 -> 0.04, 0.09, max(0.09, 0.08), 0.2, back in the input order
    assert holm([0.01, 0.04, 0.03, 0.2]) == pytest.approx([0.04, 0.09, 0.09, 0.2])


def test_holm_capped_and_monotone():
    assert holm([0.5, 0.6]) == [1.0, 1.0]
    assert holm([]) == []


def test_sha256_file_matches_hashlib(tmp_path):
    data = bytes(range(256)) * 5000  # 1.28 MB: more than one block
    p = tmp_path / "blob.bin"
    p.write_bytes(data)
    assert sha256_file(p) == hashlib.sha256(data).hexdigest()
    assert sha256_file(p, block=7) == hashlib.sha256(data).hexdigest()


def test_fail_exits_with_code_and_message(capsys):
    with pytest.raises(SystemExit) as e:
        fail("bad input")
    assert e.value.code == 2
    assert capsys.readouterr().err == "ERROR: bad input\n"


class FakeNet:
    """urlopen that fails `errors` times, then returns `body`; records requests and sleeps."""

    def __init__(self, errors, body=b"ok"):
        self.errors, self.body, self.requests, self.sleeps = errors, body, [], []

    def urlopen(self, req, timeout):
        self.requests.append((req, timeout))
        if len(self.requests) <= self.errors:
            raise OSError("connection reset")
        return io.BytesIO(self.body)


@pytest.fixture
def net(monkeypatch):
    def make(errors):
        fake = FakeNet(errors)
        monkeypatch.setattr(urllib.request, "urlopen", fake.urlopen)
        monkeypatch.setattr(download.time, "sleep", fake.sleeps.append)
        return fake

    return make


def test_fetch_retries_then_succeeds(net, capsys):
    fake = net(errors=2)
    assert download.fetch("https://example.org/x", timeout=600, backoff=15) == b"ok"
    assert fake.sleeps == [15, 30]
    assert [t for _, t in fake.requests] == [600, 600, 600]
    assert fake.requests[0][0].get_header("User-agent") == "research-client"
    assert capsys.readouterr().out.count("error (") == 2


def test_fetch_gives_up(net):
    fake = net(errors=99)
    with pytest.raises(RuntimeError, match="could not download"):
        download.fetch("https://example.org/x", attempts=3, backoff=10)
    assert len(fake.requests) == 3
    assert fake.sleeps == [10, 20, 30]
