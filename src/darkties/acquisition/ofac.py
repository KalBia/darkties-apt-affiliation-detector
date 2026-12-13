"""Download the OFAC SDN sanctions list (U.S. Treasury) in the "legacy CSV" format: SDN.CSV (entries), ALT.CSV
(aliases), SDN_COMMENTS.CSV (continuation of remarks). Source of TrickBot labels (aliases from the remarks of entries)
and of e-mail addresses for the contact bridge (docs/feasibility_tests_2026-12.md §4).

Usage:
    python -I -X utf8 -m darkties.acquisition.ofac <target_dir>     e.g. data/ofac

Layout: <dir>/raw/<file> (read-only) + <dir>/MANIFEST.csv (sha256, download date).
The list changes over time, and the Wayback Machine has only redirects at these addresses (CDX, checked 2026-12-09),
so a later copy may have other checksums than the copy of 2026-12-06 (expected/ofac.csv); darkties.reproduce then
reports a warning, not an error.
"""

import csv
import datetime
import hashlib
import os
import stat
import sys

from darkties.common.download import fetch

BASE = "https://sanctionslistservice.ofac.treas.gov/api/PublicationPreview/exports/"
FILES = ["SDN.CSV", "ALT.CSV", "SDN_COMMENTS.CSV"]
FIELDS = ["file", "source_url", "downloaded_utc", "size_bytes", "sha256"]


def main():
    target = sys.argv[1]
    folder = os.path.join(target, "raw")
    os.makedirs(folder, exist_ok=True)
    rows = []
    for name in FILES:
        url, local = BASE + name, os.path.join(folder, name)
        if os.path.exists(local):
            print(f"== {name}: already present, download skipped", flush=True)
            data = open(local, "rb").read()
            when = datetime.datetime.fromtimestamp(os.path.getmtime(local), datetime.UTC)
        else:
            print(f"== {name} <- {url}", flush=True)
            data = fetch(url)
            if data[:15].lower().startswith(b"<!doctype html") or data[:5].lower().startswith(b"<html"):
                raise RuntimeError(f"{name}: the server returned an HTML page instead of the file")
            with open(local, "wb") as f:
                f.write(data)
            os.chmod(local, stat.S_IREAD)
            when = datetime.datetime.now(datetime.UTC)
        rows.append(
            {
                "file": name,
                "source_url": url,
                "downloaded_utc": when.strftime("%Y-%m-%dT%H:%M:%SZ"),
                "size_bytes": len(data),
                "sha256": hashlib.sha256(data).hexdigest(),
            }
        )
        print(f"   {len(data)} B, sha256 {rows[-1]['sha256'][:16]}…", flush=True)
    with open(os.path.join(target, "MANIFEST.csv"), "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=FIELDS)
        w.writeheader()
        w.writerows(rows)
    print(f"MANIFEST: {len(rows)} files", flush=True)


if __name__ == "__main__":
    main()
