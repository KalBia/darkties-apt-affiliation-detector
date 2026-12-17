"""Tests of darkties.acquisition.verify_copies on synthetic directory trees (no real data). Run:
    uv run pytest tests/test_verify_copies.py

Checks: identical trees -> exit 0 with "ALL MATCH" and both manifests verified; a missing file, an extra file,
changed content, a manifest sha256 mismatch and a missing manifest in the copy -> exit 1 with the message.
Mutation: sha256_file replaced by a constant must be detected (a test must be able to fail).
"""

import contextlib
import hashlib
import io
import os
import shutil
import sys
import tempfile
from pathlib import Path

from darkties.acquisition import verify_copies as V


def sha(b):
    return hashlib.sha256(b).hexdigest()


def build(root):
    files = {
        "azsecure/raw/d1/a.zip": b"AAA",
        "doj_indictments/case1/x.pdf": b"PDF",
        "notes.txt": b"hi",
        "azsecure/MANIFEST.csv": f"dataset,file,sha256\r\nd1,a.zip,{sha(b'AAA')}\r\n".encode(),
        "doj_indictments/MANIFEST.csv": f"case,file,sha256\r\ncase1,x.pdf,{sha(b'PDF')}\r\n".encode(),
    }
    for rel, data in files.items():
        p = Path(root, rel)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(data)


def run(src, dst):
    old = sys.argv
    sys.argv = ["verify_copies", src, dst]
    buf = io.StringIO()
    try:
        with contextlib.redirect_stdout(buf):
            rc = V.main()
    finally:
        sys.argv = old
    return rc, buf.getvalue()


def check_verify(folder):
    errors = []
    src, dst = os.path.join(folder, "src"), os.path.join(folder, "dst")
    build(src)
    shutil.copytree(src, dst)
    rc, out = run(src, dst)
    if rc != 0 or "ALL MATCH" not in out or "azsecure/MANIFEST.csv: matching the manifest 1" not in out:
        errors.append(f"identical trees: rc={rc} out={out!r}")
    defects = {
        "missing file": (
            lambda d: os.remove(Path(d, "azsecure/raw/d1/a.zip")),
            "missing in the copy: azsecure/raw/d1/a.zip",
        ),
        "extra file": (lambda d: Path(d, "extra.bin").write_bytes(b"x"), "extra in the copy: extra.bin"),
        "changed content": (
            lambda d: Path(d, "azsecure/raw/d1/a.zip").write_bytes(b"BBB"),
            "different content: azsecure/raw/d1/a.zip",
        ),
        "manifest mismatch": (
            lambda d: Path(d, "azsecure/MANIFEST.csv").write_text(f"dataset,file,sha256\r\nd1,a.zip,{'0' * 64}\r\n"),
            "sha256 mismatch",
        ),
        "no manifest": (
            lambda d: os.remove(Path(d, "azsecure/MANIFEST.csv")),
            "no manifest in the copy: azsecure/MANIFEST.csv",
        ),
    }
    for name, (defect, message) in defects.items():
        d2 = os.path.join(folder, "dst_" + name.replace(" ", "_"))
        shutil.copytree(src, d2)
        defect(d2)
        rc, out = run(src, d2)
        if rc != 1 or message not in out:
            errors.append(f"{name}: rc={rc} out={out!r}")
    return errors


def test_verify_copies():
    with tempfile.TemporaryDirectory() as folder:
        assert check_verify(folder) == []


def test_mutation_detected(monkeypatch):
    """sha256_file replaced by a constant must make the changed-content defect invisible -> the check fails."""
    monkeypatch.setattr(V, "sha256_file", lambda p, **kw: "00")
    with tempfile.TemporaryDirectory() as folder:
        assert check_verify(folder) != []
