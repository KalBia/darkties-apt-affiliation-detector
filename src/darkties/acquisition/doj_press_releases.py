"""Sweep of DOJ press releases (official API) for forum nicknames.

The justice.gov API filters by title only (topic, component and body parameters are ignored; checked 2026-12-10) and
returns at most 50 results per page, so the pool is built from title keywords. A page that cannot be fetched stops
the run (an incomplete pool must not pass silently); a keyword whose fetched count differs from the count declared by
the API is reported. The pattern of a pseudonym (ALIAS_RE) and of state markers (STATE_RE) is shared with
darkties.labels.forum_mentions, so the two searches use one definition.

Usage: python -I -X utf8 -m darkties.acquisition.doj_press_releases <output_dir>
Writes: doj_raw.json (all releases), doj_candidates.json and doj_candidates.md (with a forum + a pseudonym)."""

import json
import os
import re
import sys
import time
import urllib.parse
import urllib.request
from html import unescape

from darkties.common.download import USER_AGENT

KEYWORDS = [
    "hack",
    "ransomware",
    "malware",
    "cybercriminal",
    "botnet",
    "dark web",
    "darknet",
    "carding",
    "forum",
    "cyber",
    "computer intrusion",
    "stolen data",
    "credentials",
    "marketplace",
    "access broker",
]
API = "https://www.justice.gov/api/v1/press_releases.json?"
PAGESIZE = 50

FORUMS = [
    "Exploit",
    "XSS",
    "RAMP",
    "BreachForums",
    "Breach Forums",
    "RaidForums",
    "Raid Forums",
    "Hack Forums",
    "HackForums",
    "Verified",
    "Mazafaka",
    "Maza",
    "Club2Card",
    "Altenen",
    "fuckav",
    "Omerta",
    "Sniff3r",
    "L33t",
    "Infraud",
    "CardingMafia",
    "Cracked",
    "Nulled",
    "Dread",
    "Genesis Market",
    "Carder.su",
    "CarderPlanet",
    "DirectConnection",
    "Darkode",
    "Lolzteam",
    "WWH-Club",
    "Antichat",
    "Damagelab",
    "BHF",
    "Joker's Stash",
    "Hydra",
    "Empire Market",
    "AlphaBay",
    "Hansa",
    "Wall Street Market",
]
FORUM_RE = re.compile(r"\b(" + "|".join(re.escape(f) for f in FORUMS) + r")\b", re.I)
FORUM_WORD = re.compile(
    r"\b(online|criminal|cybercrim\w*|hack\w*|underground|dark ?web|russian[- ]language)\s+forums?\b", re.I
)
ALIAS_RE = re.compile(
    r"(?:a/k/a|aka|also known as|known online as|online (?:moniker|alias|persona|handle|nickname)s?|moniker|"
    r"under the (?:alias|name|moniker|handle)|username|user name|handle|nickname)"
    r"\s*,?\s*(?:of\s+)?[“\"']([^”\"']{2,40})[”\"']",
    re.I,
)
STATE_RE = re.compile(
    r"\b(GRU|FSB|SVR|Ministry of State Security|MSS|People's Liberation Army|PLA Unit|Unit \d{5}|"
    r"North Korea\w*|DPRK|Reconnaissance General Bureau|IRGC|Islamic Revolutionary Guard|"
    r"state[- ]sponsored|on behalf of the (?:government|Russian|Chinese|Iranian)|intelligence service|espionage)\b",
    re.I,
)


def caseless(s):
    """Sort key: case-insensitive, ties ("HANSA", "Hansa") by the string itself, so the order does not depend on the
    iteration order of a set (which changes with the hash seed of each process)."""
    return (s.lower(), s)


def html_text(html):
    """Plain text of the HTML body of a release (tags removed, entities decoded, whitespace collapsed)."""
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", unescape(html or "")))


def fetch(word, page, attempts=4):
    """One result page for a title word; raises after `attempts` failures (a missing page = incomplete pool)."""
    url = API + urllib.parse.urlencode({"parameters[title]": word, "pagesize": PAGESIZE, "page": page})
    req = urllib.request.Request(url, headers=USER_AGENT)
    for attempt in range(attempts):
        try:
            with urllib.request.urlopen(req, timeout=120) as r:
                return json.load(r)
        except Exception as e:
            print(f"  error {word!r} page {page}: {e}; retrying", flush=True)
            time.sleep(15 * (attempt + 1))
    raise RuntimeError(f"could not fetch {word!r} page {page}")


def fetch_pool(words):
    """All releases whose title contains one of `words`, without duplicates: {uuid or url: release}."""
    releases = {}
    for word in words:
        page, n = 0, 0
        while True:
            d = fetch(word, page)
            total = int(d.get("metadata", {}).get("resultset", {}).get("count", 0))
            for p in d.get("results", []):
                releases[p.get("uuid") or p.get("url")] = p
                n += 1
            page += 1
            if page * PAGESIZE >= total or not d.get("results"):
                break
            time.sleep(1.5)
        print(f"{word!r}: API {total}, fetched {n} (unique so far: {len(releases)})", flush=True)
        if n != total:
            print(f"  WARNING: fetched {n}, the API declares {total}", flush=True)
        time.sleep(1.5)
    return releases


def save_pool(releases, out):
    """Write the pool as <out>/doj_raw.json (one JSON list of full records, field `body` included)."""
    os.makedirs(out, exist_ok=True)  # 2026-11-22: the missing step was found by the reproduction test on an empty dir
    with open(os.path.join(out, "doj_raw.json"), "w", encoding="utf-8") as f:
        json.dump(list(releases.values()), f, ensure_ascii=False)


def main():
    out = sys.argv[1]
    releases = fetch_pool(KEYWORDS)
    save_pool(releases, out)

    cands = []
    for p in releases.values():
        body = html_text(p.get("body"))
        forums = sorted(
            {m.group(1) for m in FORUM_RE.finditer(body)} | {m.group(0) for m in FORUM_WORD.finditer(body)},
            key=caseless,
        )
        aliases = sorted({m.group(1).strip() for m in ALIAS_RE.finditer(body)})
        if not forums or not aliases:
            continue
        state = sorted({m.group(1) for m in STATE_RE.finditer(body)}, key=caseless)
        date = time.strftime("%Y-%m-%d", time.gmtime(int(p.get("date") or 0)))
        snippets = []
        for m in FORUM_RE.finditer(body):
            s, e = max(0, m.start() - 200), min(len(body), m.end() + 200)
            snippets.append(body[s:e])
            if len(snippets) >= 3:
                break
        cands.append(
            {
                "date": date,
                "title": p.get("title"),
                "url": p.get("url"),
                "forums": forums,
                "aliases": aliases,
                "state_markers": state,
                "snippets": snippets,
            }
        )

    cands.sort(key=lambda c: c["date"])
    with open(f"{out}/doj_candidates.json", "w", encoding="utf-8") as f:
        json.dump(cands, f, ensure_ascii=False, indent=1)
    with open(f"{out}/doj_candidates.md", "w", encoding="utf-8") as f:
        for c in cands:
            f.write(
                f"## {c['date']} | {c['title']}\n{c['url']}\n- forums: {', '.join(c['forums'])}\n"
                f"- pseudonyms: {', '.join(c['aliases'])}\n"
                f"- state markers: {', '.join(c['state_markers']) or '—'}\n\n"
            )
    print(f"\nReleases: {len(releases)}; candidates (forum + pseudonym): {len(cands)}")
    print(f"with state markers: {sum(1 for c in cands if c['state_markers'])}")


if __name__ == "__main__":
    main()
