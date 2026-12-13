"""Error exit and file checksums."""

import hashlib
import sys


def fail(msg, code=2):
    """Print `ERROR: msg` to stderr and exit (code 2 = bad input, the convention of the evaluation tools)."""
    print("ERROR:", msg, file=sys.stderr)
    sys.exit(code)


def sha256_file(path, block=1 << 20):
    """SHA-256 of a file, read in blocks (archives of hundreds of MB do not have to fit in memory)."""
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for b in iter(lambda: f.read(block), b""):
            h.update(b)
    return h.hexdigest()
