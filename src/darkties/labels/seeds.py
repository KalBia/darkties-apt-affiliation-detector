"""Build the seed list (pseudonyms from official DOJ attribution) from the three label tables
(docs/feasibility_tests_2026-11.md §3, docs/feasibility_tests_2026-11_part2.md §1).

Usage:
    python -I -X utf8 -m darkties.labels.seeds data/doj_2026-11-17/doj_candidates.json data/seeds \
        data/seeds/seeds_v0.csv

Inputs (directory with the label tables; in the repository: inputs/):
- labels_groups.csv   group_id, name, type (financial | state | mixed), category (apt | collaboration | outside -
                      decision 7, protocol §3.1: A in the positive class, B in the class as L2, C outside the class;
                      read by the fold generator, not included in the seed list), attck (group ID in MITRE ATT&CK),
                      notes
- labels_actors.csv   actor_id, description (role, NO real names), link_source (document linking the aliases of one
                      person)
- labels_aliases.csv  alias, actor_id, group_id, level (L1|L2|L3), tier (gold|silver|bronze), channel (forum or other
                      channel where the alias is documented; empty = unknown), document, page, public_date, notes
- doj_candidates.json output of darkties.acquisition.doj_press_releases; Infraud and GozNym pseudonyms are added
                      automatically (only single-word ones - no first and last names), each as a separate actor.
- optionally <dir>/surname_check.txt - list of surnames (one per line) that must not appear in the descriptive columns
  (description, notes, document, link_source). The file is kept ONLY in the local data, never in the repository; when
  it is missing, this check is skipped.

Output: seeds_v0.csv - columns nick, group, group_type, level, tier, source, public_date, actor_id, group_id.
Validation errors stop the build (exit 2) and nothing is written.
"""

import csv
import json
import os
import re
import sys

TYPES = {"financial", "state", "mixed"}
CATEGORIES = {"apt", "collaboration", "outside"}
LEVELS = {"L1", "L2", "L3"}
TIERS = {"gold", "silver", "bronze"}
COLUMNS = {
    "labels_groups.csv": ["group_id", "name", "type", "category", "attck", "notes"],
    "labels_actors.csv": ["actor_id", "description", "link_source"],
    "labels_aliases.csv": [
        "alias",
        "actor_id",
        "group_id",
        "level",
        "tier",
        "channel",
        "document",
        "page",
        "public_date",
        "notes",
    ],
}
FIELDS = ["nick", "group", "group_type", "level", "tier", "source", "public_date", "actor_id", "group_id"]
AUTO = {
    "infraud": ("Thirty-six Defendants", "2018-02-07", "DOJ press release 2018-02-07"),
    "goznym": ("GozNym", "2019-05-16", "DOJ press release 2019-05-16"),
}


def read_table(folder, name, errors):
    path = os.path.join(folder, name)
    # utf-8-sig: accepts the BOM that Excel and PowerShell 5.1 add when saving
    r = csv.DictReader(open(path, encoding="utf-8-sig"))
    if r.fieldnames != COLUMNS[name]:
        errors.append(f"{name}: columns {r.fieldnames}, expected {COLUMNS[name]}")
        return []
    return [{k: (v or "").strip() for k, v in w.items()} for w in r]


def report_and_exit(errors):
    print("VALIDATION ERRORS (nothing written):")
    for e in errors:
        print("  -", e)
    sys.exit(2)


def main():
    src_json, folder, out_csv = sys.argv[1:4]
    errors = []
    groups = read_table(folder, "labels_groups.csv", errors)
    actors = read_table(folder, "labels_actors.csv", errors)
    aliases = read_table(folder, "labels_aliases.csv", errors)
    if errors:  # wrong headers - further checks would only give derived errors
        report_and_exit(errors)
    G = {g["group_id"]: g for g in groups}
    A = {a["actor_id"]: a for a in actors}
    if len(G) != len(groups):
        errors.append("labels_groups.csv: repeated group_id")
    if len(A) != len(actors):
        errors.append("labels_actors.csv: repeated actor_id")
    for g in groups:
        if g["type"] not in TYPES:
            errors.append(f"group {g['group_id']}: type '{g['type']}' not in {sorted(TYPES)}")
        if g["category"] not in CATEGORIES:
            errors.append(f"group {g['group_id']}: category '{g['category']}' not in {sorted(CATEGORIES)}")
    used, keys = set(), set()
    for i, a in enumerate(aliases, start=2):
        if not a["alias"]:
            errors.append(f"aliases row {i}: empty alias")
        if a["actor_id"] not in A:
            errors.append(f"aliases row {i} ({a['alias']}): unknown actor_id '{a['actor_id']}'")
        if a["group_id"] not in G:
            errors.append(f"aliases row {i} ({a['alias']}): unknown group_id '{a['group_id']}'")
        if a["level"] not in LEVELS:
            errors.append(f"aliases row {i} ({a['alias']}): level '{a['level']}' not in {sorted(LEVELS)}")
        if a["tier"] not in TIERS:
            errors.append(f"aliases row {i} ({a['alias']}): tier '{a['tier']}' not in {sorted(TIERS)}")
        if not a["document"] or not a["public_date"]:
            errors.append(f"aliases row {i} ({a['alias']}): missing document or public date")
        k = (a["alias"].lower(), a["group_id"])
        if k in keys:
            errors.append(f"aliases row {i}: repeated alias '{a['alias']}' in group {a['group_id']}")
        keys.add(k)
        used.add(a["actor_id"])
    unused = sorted(set(A) - used)
    if unused:
        errors.append(f"actors without any alias: {unused}")
    check = os.path.join(folder, "surname_check.txt")
    if os.path.exists(check):
        names = [n.strip() for n in open(check, encoding="utf-8") if n.strip()]
        descriptive = (
            [(f"actor {a['actor_id']}", a["description"] + " " + a["link_source"]) for a in actors]
            + [(f"alias {a['alias']}", " ".join((a["notes"], a["document"], a["channel"]))) for a in aliases]
            + [(f"group {g['group_id']}", g["name"] + " " + g["notes"]) for g in groups]
        )
        for where, text in descriptive:
            for n in names:
                if re.search(rf"\b{re.escape(n)}\b", text, re.I):
                    errors.append(f"{where}: a surname from the check list in a descriptive column")
        print(f"surname check: {len(names)} on the list")
    else:
        print("surname check: skipped (no surname_check.txt)")
    if errors:
        report_and_exit(errors)

    out = []
    for a in aliases:
        g = G[a["group_id"]]
        src = a["document"] + (f" p. {a['page']}" if a["page"] else "") + (f"; {a['channel']}" if a["channel"] else "")
        out.append(
            {
                "nick": a["alias"],
                "group": g["name"],
                "group_type": g["type"],
                "level": a["level"],
                "tier": a["tier"],
                "source": src,
                "public_date": a["public_date"],
                "actor_id": a["actor_id"],
                "group_id": a["group_id"],
            }
        )
    for c in json.load(open(src_json, encoding="utf-8")):
        for gid, (phrase, date, src) in AUTO.items():
            if phrase.lower() in c["title"].lower():
                if gid not in G:
                    print(f"ERROR: no group '{gid}' in labels_groups.csv")
                    sys.exit(2)
                nicks = {re.sub(r"[,;.]+$", "", x).strip() for x in c["aliases"]}
                for n in sorted(x for x in nicks if x and " " not in x):
                    if (n.lower(), gid) in keys:
                        continue
                    keys.add((n.lower(), gid))
                    out.append(
                        {
                            "nick": n,
                            "group": G[gid]["name"],
                            "group_type": G[gid]["type"],
                            "level": "L3",
                            "tier": "gold",
                            "source": src,
                            "public_date": date,
                            "actor_id": f"{gid}_{re.sub(r'[^a-z0-9]+', '_', n.lower()).strip('_')}",
                            "group_id": gid,
                        }
                    )
    with open(out_csv, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=FIELDS)
        w.writeheader()
        w.writerows(out)
    print(f"seeds: {len(out)}; actors (hand-made): {len(A)}; groups: {len(G)}")


if __name__ == "__main__":
    main()
