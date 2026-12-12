"""Download data from the Conti leak (2022) from the repository of the paper by Manatova, McGrath, Camp
(J. Cybersecurity 2026, doi:10.1093/cybsec/tyag014) - rationale: docs/feasibility_tests_2026-11.md. The repository is
pinned to a commit (reproducibility).

Usage:
    python -I -X utf8 -m darkties.acquisition.conti <target_dir>
    e.g. python -I -X utf8 -m darkties.acquisition.conti data/conti

Downloads only: the final graph of the paper (graphml), the alias map, the user list and the two chat logs (Jabber +
"chat") from which the paper built the graph. Does NOT download: .pkl files (pickle runs code on load), Rocket.Chat
logs (the paper does not use them for the graph), internal documents of the group, or code.
Layout: <dir>/raw/<file> (read-only) + <dir>/MANIFEST.csv (sha256).
Safety: the files are untrusted - the script neither runs nor parses anything in them.
"""
import csv, datetime, hashlib, os, stat, sys, time, urllib.parse, urllib.request

REPO = "dalyapraz/conti-org-analysis"
COMMIT = "73222516ebf963fcca6fb0dc7e452fc8ebf0967f"  # main of 2026-07-06 (checked via the GitHub API 2026-11-20)
FILES = [  # path in the repository -> local name
    ("analysis/structure/graph_clusters.graphml", "graph_clusters.graphml"),
    ("data/logs/user match list.json", "user_match_list.json"),
    ("data/user_lists/users.txt", "users.txt"),
    ("data/user_lists/users_clean.txt", "users_clean.txt"),
    ("data/logs/jabber_logs.json", "jabber_logs.json"),
    ("data/logs/chat_logs.json", "chat_logs.json"),
]
UA = {"User-Agent": "research-client"}
FIELDS = ["file", "source_url", "commit", "downloaded_utc", "size_bytes", "sha256"]


def http(url, timeout=600):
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
    for path, name in FILES:
        url = f"https://raw.githubusercontent.com/{REPO}/{COMMIT}/{urllib.parse.quote(path)}"
        local = os.path.join(folder, name)
        if os.path.exists(local):
            print(f"== {name}: already present, download skipped", flush=True)
            data = open(local, "rb").read()
        else:
            print(f"== {name} <- {url}", flush=True)
            data = http(url)
            if data[:15].lower().startswith(b"<!doctype html"):
                raise RuntimeError(f"{name}: the server returned an HTML page instead of the file")
            with open(local, "wb") as f:
                f.write(data)
            os.chmod(local, stat.S_IREAD)
        rows.append({"file": name, "source_url": url, "commit": COMMIT,
                     "downloaded_utc": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
                     "size_bytes": len(data), "sha256": hashlib.sha256(data).hexdigest()})
        print(f"   {len(data)} B, sha256 {rows[-1]['sha256'][:16]}…", flush=True)
    with open(os.path.join(target, "MANIFEST.csv"), "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=FIELDS)
        w.writeheader()
        w.writerows(rows)
    print(f"MANIFEST: {len(rows)} files", flush=True)


if __name__ == "__main__":
    main()
