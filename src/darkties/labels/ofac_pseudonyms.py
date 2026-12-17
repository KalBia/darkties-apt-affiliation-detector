"""Online pseudonyms of persons on the OFAC SDN sanctions list (CYBER programs) that are not yet seeds, as a seed list
for L1 account linking and for later corpora (feasibility part 3 §11).

Usage:
    python -I -X utf8 -m darkties.labels.ofac_pseudonyms data/ofac/raw data/seeds/seeds_v0.csv \
        data/ofac/ofac_new_pseudonyms.csv

Input: the OFAC legacy CSV files (format in darkties.labels.ofac_contacts) and the current seed list.
Rules:
- entries of type "individual" whose program contains "CYBER"; entries of a BURMA program are skipped (they carry
  the CYBER tag for other reasons and have no online pseudonyms of interest);
- a pseudonym is an alternative name from ALT.CSV without a comma (OFAC writes real names as "SURNAME, Given") or a
  quoted "a.k.a. 'X'" in the remarks (OFAC keeps online handles there, e.g. TrickBot 2023);
- pseudonyms already in the seed list (case-insensitive) are left out;
- group = the "Linked To:" targets of the entry (e.g. EVIL CORP, ZSERVERS; a target that is a person is written as
  "OFAC SDN <its entry number>"), else "OFAC <program>"; every entry is one actor (actor_id ofac_<entry number>);
  level L3, tier gold, as for an official attribution.
The remarks are joined from SDN.CSV and SDN_COMMENTS.CSV by darkties.labels.ofac_contacts.remarks (the continuation
can split a word).
Output columns are those of seeds_v0.csv, so darkties.labels.account_linking reads the file with --seeds. On screen:
counts per group (no names; a pseudonym that contains a comma is never written).
"""

import csv
import re
import sys
from collections import Counter, defaultdict

from darkties.labels.ofac_contacts import read_rows, remarks, value
from darkties.labels.seeds import FIELDS

AKA = re.compile(r"a\.k\.a\.?\s*['‘“\"]([^'’”\"]{2,40})['’”\"]", re.I)
LINKED = re.compile(r"Linked To: ([^;.]+)")


def cyber_individuals(folder):
    """ent_num -> {'program', 'remarks', 'aka', 'linked'} for persons of the CYBER programs (BURMA programs skipped).
    'linked' = the "Linked To:" targets; a target written as a person ("SURNAME, Given") is replaced by the number of
    its own SDN entry, so no real name is carried on."""
    entries, name_to_ent = {}, {}
    for r in read_rows(f"{folder}/SDN.CSV"):
        name_to_ent[r[1]] = r[0]
        if len(r) >= 12 and "CYBER" in r[3].upper() and "BURMA" not in r[3].upper() and r[2].lower() == "individual":
            entries[r[0]] = {"program": r[3], "aka": set()}
    for ent, text in remarks(folder, set(entries)).items():
        entries[ent]["remarks"] = text
    alt = defaultdict(set)
    for r in read_rows(f"{folder}/ALT.CSV"):
        if r[0] in entries and len(r) >= 4 and value(r[3]):
            alt[r[0]].add(value(r[3]))
    for ent, e in entries.items():
        e["aka"] = {a.strip() for a in (alt[ent] | set(AKA.findall(e["remarks"]))) if "," not in a}
        e["linked"] = sorted(
            {
                (f"OFAC SDN {name_to_ent[t]}" if t in name_to_ent else "OFAC SDN person") if "," in t else t
                for t in (x.strip() for x in LINKED.findall(e["remarks"]))
            }
        )
    return entries


def group_id(group):
    return "ofac_" + re.sub(r"\W+", "_", group.lower())[:30]


def new_pseudonyms(entries, seed_nicks):
    """Seed-list rows for the pseudonyms not in `seed_nicks` (lower-case), sorted by entry number and pseudonym."""
    rows = []
    for ent in sorted(entries, key=int):
        e = entries[ent]
        group = ";".join(e["linked"]) or "OFAC " + e["program"]
        for a in sorted(e["aka"]):
            if a.lower() in seed_nicks:
                continue
            rows.append(
                {
                    "nick": a,
                    "group": group,
                    "group_type": "",
                    "level": "L3",
                    "tier": "gold",
                    "source": f"OFAC SDN {ent}",
                    "public_date": "",
                    "actor_id": f"ofac_{ent}",
                    "group_id": group_id(group),
                }
            )
    return rows


def main():
    if len(sys.argv) != 4:
        sys.exit(__doc__)
    folder, seeds_csv, out = sys.argv[1:]
    with open(seeds_csv, encoding="utf-8") as f:
        seed_nicks = {r["nick"].strip().lower() for r in csv.DictReader(f)}
    entries = cyber_individuals(folder)
    with_aka = {k for k, e in entries.items() if e["aka"]}
    rows = new_pseudonyms(entries, seed_nicks)
    with open(out, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=FIELDS, lineterminator="\n")
        w.writeheader()
        w.writerows(rows)
    print(
        f"CYBER persons: {len(entries)}; with a pseudonym: {len(with_aka)}; pseudonyms not yet seeds: {len(rows)} "
        f"of {len({r['actor_id'] for r in rows})} persons"
    )
    for g, n in sorted(Counter(r["group"] for r in rows).items(), key=lambda x: (-x[1], x[0])):
        print(f"  {n:3d}  {g}")
    print(f"-> {out}")


if __name__ == "__main__":
    main()
