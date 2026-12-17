"""Download DOJ indictments / complaints (PDF) from the Wayback Machine according to a manifest (URL, timestamp,
sha256).

Usage:
    python -I -X utf8 -m darkties.acquisition.doj_indictments expected/doj_indictments.csv data/doj_indictments

Manifest: columns case, file, source_url, wayback_timestamp, sha256 (generated from the manifest of our download,
data/doj_indictments/MANIFEST.csv). Files go to <dir>/<case>/<file>, read-only; sha256 must match the manifest (exit 1
on a mismatch). The PDFs are untrusted - the script neither runs nor parses anything in them.
"""

import csv
import hashlib
import os
import stat
import sys

from darkties.common.download import fetch


def main():
    manifest, target = sys.argv[1:3]
    bad = 0
    for r in csv.DictReader(open(manifest, encoding="utf-8")):
        folder = os.path.join(target, r["case"])
        os.makedirs(folder, exist_ok=True)
        local = os.path.join(folder, r["file"])
        if os.path.exists(local):
            data = open(local, "rb").read()
        else:
            url = f"https://web.archive.org/web/{r['wayback_timestamp']}id_/{r['source_url']}"
            print(f"== {r['case']}/{r['file']} <- {url}", flush=True)
            data = fetch(url)
            with open(local, "wb") as f:
                f.write(data)
            os.chmod(local, stat.S_IREAD)
        h = hashlib.sha256(data).hexdigest()
        ok = h == r["sha256"]
        bad += not ok
        print(f"   {r['file']}: {len(data)} B, sha256 {'matches' if ok else 'MISMATCH ' + h[:16]}", flush=True)
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
