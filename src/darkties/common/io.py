"""Error exit, file checksums and reading CSV tables with required columns."""

import csv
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


def read_csv(path, required=()):
    """Rows (dicts) and column names of a UTF-8 CSV file (a BOM is allowed); exits via fail() when a column of
    `required` is missing."""
    with open(path, encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        fields = reader.fieldnames or []
        missing = [k for k in required if k not in fields]
        if missing:
            fail(f"{path}: missing columns {missing} (present: {fields})")
        return list(reader), fields
