"""Download the archived AZSecure datasets (hacker forums) from the Wayback Machine (rationale:
docs/feasibility_tests_2026-11.md).

Usage:
    python -I -X utf8 -m darkties.acquisition.azsecure <target_dir> [dataset ...]
    e.g. python -I -X utf8 -m darkties.acquisition.azsecure data/azsecure damagelab

Layout: <dir>/raw/<dataset>/<file> (read-only) + <dir>/MANIFEST.csv.
Safety: the files are untrusted - nothing in them is executed; a ZIP is only tested (zipfile.testzip) and listed
(names, sizes), never extracted.
"""

import csv
import datetime
import hashlib
import json
import os
import stat
import sys
import time
import urllib.parse
import zipfile

from darkties.common.download import fetch

BASE = "https://dibbs.ai.arizona.edu/dibbs/"
DATASETS = {  # directory on the AZSecure server -> description
    "antichat": "AntiChat (RU)",
    "webkillforum": "Webkill (RU)",
    "xakepokforum": "Xakepok (RU)",
    "damagelab": "DamageLab (RU)",
    "exetoolsforum": "ExeTools (EN)",
    "crackingarenaforum": "CrackingArena (EN)",
    "hackhoundforum": "HackHound (EN)",
    "crackingfireforum": "CrackingFire (EN)",
    "garage4hackers": "Garage4Hackers (EN)",
    "darknetforums": "Dark Net Forums 2019 (EN/RU)",
}
FIELDS = [
    "dataset",
    "file",
    "source_url",
    "wayback_timestamp",
    "downloaded_utc",
    "size_bytes",
    "sha256",
    "zip_ok",
    "contents",
]


def http(url):
    """Wayback Machine: large archives (long timeout) and a server that throttles (longer back-off)."""
    return fetch(url, timeout=600, backoff=15)


def captures(dataset):
    """Latest capture with status 200 for every file in the dataset directory (CDX API)."""
    q = urllib.parse.urlencode(
        {
            "url": f"dibbs.ai.arizona.edu/dibbs/{dataset}/*",
            "output": "json",
            "fl": "original,timestamp,statuscode",
            "filter": "statuscode:200",
        }
    )
    rows = json.loads(http("https://web.archive.org/cdx/search/cdx?" + q))[1:]
    latest = {}
    for orig, ts, _ in rows:
        name = orig.rsplit("/", 1)[-1]
        if name and (name not in latest or ts > latest[name][1]):
            latest[name] = (orig, ts)
    return latest


def main():
    target = sys.argv[1]
    chosen = sys.argv[2:] or list(DATASETS)
    manifest = os.path.join(target, "MANIFEST.csv")
    known = {}
    if os.path.exists(manifest):
        with open(manifest, encoding="utf-8", newline="") as f:
            known = {(r["dataset"], r["file"]): r for r in csv.DictReader(f)}
    for dataset in chosen:
        assert dataset in DATASETS, f"unknown dataset {dataset}"
        print(f"== {dataset}: {DATASETS[dataset]}", flush=True)
        folder = os.path.join(target, "raw", dataset)
        os.makedirs(folder, exist_ok=True)
        for name, (orig, ts) in sorted(captures(dataset).items()):
            path = os.path.join(folder, name)
            if os.path.exists(path) and (dataset, name) in known:
                print(f"   {name}: already present - skipped")
                continue
            data = http(f"https://web.archive.org/web/{ts}id_/{orig}")
            digest = hashlib.sha256(data).hexdigest()
            tmp = path + ".part"
            with open(tmp, "wb") as f:
                f.write(data)
            zip_ok, contents = "", ""
            if name.lower().endswith(".zip"):
                try:
                    with zipfile.ZipFile(tmp) as z:
                        bad = z.testzip()
                        zip_ok = "yes" if bad is None else f"NO ({bad})"
                        contents = "; ".join(f"{i.filename} ({i.file_size} B)" for i in z.infolist())
                except zipfile.BadZipFile as e:
                    zip_ok = f"NO ({e})"
            if os.path.exists(path):  # file without a manifest row (e.g. interrupted run) - it was read-only
                os.chmod(path, stat.S_IREAD | stat.S_IWRITE)
            os.replace(tmp, path)
            os.chmod(path, stat.S_IREAD)  # read-only
            known[(dataset, name)] = {
                "dataset": dataset,
                "file": name,
                "source_url": orig,
                "wayback_timestamp": ts,
                "downloaded_utc": datetime.datetime.now(datetime.UTC).isoformat(timespec="seconds"),
                "size_bytes": len(data),
                "sha256": digest,
                "zip_ok": zip_ok,
                "contents": contents,
            }
            print(
                f"   {name}: {len(data)} B, sha256 {digest[:12]}, zip_ok={zip_ok or '-'} {contents[:150]}", flush=True
            )
            with open(manifest, "w", encoding="utf-8", newline="") as f:
                w = csv.DictWriter(f, fieldnames=FIELDS)
                w.writeheader()
                w.writerows(sorted(known.values(), key=lambda r: (r["dataset"], r["file"])))
            time.sleep(5)
        time.sleep(5)


if __name__ == "__main__":
    main()
