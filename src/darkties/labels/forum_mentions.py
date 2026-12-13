"""Which official documents name the forums of our corpus (AZSecure): full-text search of DOJ press releases.

Searches the body of every release (JSON from the DOJ API) for the names of the 12 AZSecure forums with their spelling
variants (domains, hyphens). Silk Road and Wall Street Market are drug markets of the corpus and almost always concern
trade, not the groups of the labels, so releases naming only them are counted separately. For each hit it records the
date, title, URL, forums, pseudonyms of the same release and state markers (patterns of
darkties.acquisition.doj_press_releases) and up to two passages around each forum name. The passages are official text
of the press releases, not forum content, so the report prints them for the hacking forums.
Report: docs/feasibility_tests_2026-12.md §11 (part 3).

Usage:
    python -I -X utf8 -m darkties.labels.forum_mentions --releases data/doj_2026-11-17/doj_raw.json \
        data/doj_extended/doj_raw.json --out data/doj_extended/forum_mentions.json
"""

import argparse
import json
import os
import re
import time

from darkties.acquisition.doj_press_releases import ALIAS_RE, STATE_RE, caseless, html_text

# AZSecure forums (12) with the spelling variants seen in documents
FORUMS = {
    "antichat": r"anti-?chat(?:\.ru|\.net)?",
    "damagelab": r"damage-?lab(?:\.org)?",
    "xakepok": r"xakep(?:ok)?(?:\.ru|\.net)?",
    "exetools": r"exe-?tools(?:\.com)?",
    "rutor": r"rutor(?:\.org|\.info)?",
    "garage4hackers": r"garage4hackers",
    "crackingarena": r"cracking-?arena",
    "crackingfire": r"cracking-?fire",
    "hackhound": r"hack-?hound",
    "webkill": r"webkill",
    "silkroad": r"silk road",
    "wallstreet": r"wall street market",
}
DRUG_MARKETS = {"silkroad", "wallstreet"}
FORUMS_RE = {k: re.compile(r"\b" + v + r"\b", re.I) for k, v in FORUMS.items()}


def search(releases, context=160):
    """Releases naming at least one AZSecure forum, sorted by date."""
    results = []
    for p in releases:
        body = html_text(p.get("body"))
        forums = {}
        for name, rx in FORUMS_RE.items():
            hits = list(rx.finditer(body))
            if hits:
                forums[name] = [body[max(0, x.start() - context) : x.end() + context] for x in hits[:2]]
        if not forums:
            continue
        results.append(
            {
                "date": time.strftime("%Y-%m-%d", time.gmtime(int(p.get("date") or 0))),
                "title": p.get("title"),
                "url": p.get("url"),
                "forums": sorted(forums),
                "drug_markets_only": set(forums) <= DRUG_MARKETS,
                "aliases": sorted({m.group(1).strip() for m in ALIAS_RE.finditer(body)}),
                "state_markers": sorted({m.group(1) for m in STATE_RE.finditer(body)}, key=caseless),
                "context": forums,
            }
        )
    results.sort(key=lambda w: w["date"])
    return results


def load(paths):
    """Releases of all files, without duplicates (key: uuid, else url)."""
    releases = {}
    for path in paths:
        with open(path, encoding="utf-8") as f:
            for p in json.load(f):
                releases[p.get("uuid") or p.get("url")] = p
    return releases


def report(n_releases, results):
    """Report lines: counts, hits per forum, and the hits on hacking forums with their passages."""
    lines = [
        f"releases: {n_releases}; naming an AZSecure forum: {len(results)} "
        f"(of which only Silk Road / Wall Street Market: {sum(w['drug_markets_only'] for w in results)})"
    ]
    count = {}
    for w in results:
        for name in w["forums"]:
            count[name] = count.get(name, 0) + 1
    lines.append("by forum: " + ", ".join(f"{k} {v}" for k, v in sorted(count.items(), key=lambda x: (-x[1], x[0]))))
    hacking = [w for w in results if not w["drug_markets_only"]]
    lines.append(f"naming a hacking forum: {len(hacking)}")
    for w in hacking:
        lines += [
            "",
            f"{w['date']} | {w['title']}",
            f"  {w['url']}",
            f"  forums: {w['forums']}; pseudonyms: {w['aliases']}; state markers: {w['state_markers']}",
        ]
        lines += [f"  [{name}] ...{ks[0]}..." for name, ks in w["context"].items() if name not in DRUG_MARKETS]
    return lines


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--releases", nargs="+", required=True, help="doj_raw.json files (DOJ API records)")
    ap.add_argument("--out", required=True, help="JSON with one record per release naming an AZSecure forum")
    a = ap.parse_args(argv)
    releases = load(a.releases)
    results = search(releases.values())
    os.makedirs(os.path.dirname(a.out) or ".", exist_ok=True)
    with open(a.out, "w", encoding="utf-8") as f:
        json.dump(results, f, ensure_ascii=False, indent=1)
    print("\n".join(report(len(releases), results)))


if __name__ == "__main__":
    main()
