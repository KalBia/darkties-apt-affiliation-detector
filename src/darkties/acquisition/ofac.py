"""Download the OFAC SDN sanctions list (U.S. Treasury) in the "legacy CSV" format: SDN.CSV (entries), ALT.CSV
(aliases), SDN_COMMENTS.CSV (continuation of remarks). Source of TrickBot labels (aliases from the remarks of entries)
and of e-mail addresses for A6.4.

Usage:
    python -I -X utf8 -m darkties.acquisition.ofac <target_dir>     e.g. data/ofac

Layout: <dir>/raw/<file> (read-only) + <dir>/MANIFEST.csv (sha256, download date).
The list changes over time, and the Wayback Machine has only redirects at these addresses (CDX, checked 2026-12-09),
so a later copy may have other checksums than the copy of 2026-12-06 (expected/ofac.csv); darkties.reproduce then
reports a warning, not an error.
"""
import csv, datetime, hashlib, os, stat, sys, time, urllib.request

BASE = "https://sanctionslistservice.ofac.treas.gov/api/PublicationPreview/exports/"
FILES = ["SDN.CSV", "ALT.CSV", "SDN_COMMENTS.CSV"]
UA = {"User-Agent": "research-client"}
FIELDS = ["file", "source_url", "downloaded_utc", "size_bytes", "sha256"]


def http(url, timeout=300):
    for attempt in range(4):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=timeout) as r:
                return r.read()
        except Exception as e:
            print(f"   error ({attempt + 1}/4): {e}", flush=True)
            time.sleep(10 * (attempt + 1))
    raise RuntimeError(f"could not download {url}")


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
            when = datetime.datetime.fromtimestamp(os.path.getmtime(local), datetime.timezone.utc)
        else:
            print(f"== {name} <- {url}", flush=True)
            data = http(url)
            if data[:15].lower().startswith(b"<!doctype html") or data[:5].lower().startswith(b"<html"):
                raise RuntimeError(f"{name}: the server returned an HTML page instead of the file")
            with open(local, "wb") as f:
                f.write(data)
            os.chmod(local, stat.S_IREAD)
            when = datetime.datetime.now(datetime.timezone.utc)
        rows.append({"file": name, "source_url": url, "downloaded_utc": when.strftime("%Y-%m-%dT%H:%M:%SZ"),
                     "size_bytes": len(data), "sha256": hashlib.sha256(data).hexdigest()})
        print(f"   {len(data)} B, sha256 {rows[-1]['sha256'][:16]}…", flush=True)
    with open(os.path.join(target, "MANIFEST.csv"), "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=FIELDS)
        w.writeheader()
        w.writerows(rows)
    print(f"MANIFEST: {len(rows)} files", flush=True)


if __name__ == "__main__":
    main()
