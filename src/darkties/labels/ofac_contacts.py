"""E-mail addresses from OFAC SDN sanctions list entries (CYBER programs) - identifiers for the contact bridge
(darkties.labels.contact_search; docs/feasibility_tests_2026-12.md §4).

Usage:
    python -I -X utf8 -m darkties.labels.ofac_contacts data/ofac/raw data/seeds/labels_aliases.csv \
        data/ofac/ofac_cyber_contacts.csv

Input: the OFAC files SDN.CSV, ALT.CSV, SDN_COMMENTS.CSV (no headers; OFAC "legacy CSV" format:
SDN.CSV = ent_num, SDN_Name, SDN_Type, Program, Title, Call_Sign, Vess_type, Tonnage, GRT, Vess_flag, Vess_owner,
Remarks; ALT.CSV = ent_num, alt_num, alt_type, alt_name, alt_remarks; SDN_COMMENTS.CSV = ent_num, continuation of
Remarks). An empty value in the OFAC files is "-0- ".

Takes entries whose program contains "CYBER". Pseudonyms = alt_name from ALT.CSV and "a.k.a. 'X'" from the remarks
(OFAC keeps online pseudonyms there, e.g. TrickBot 2023); e-mails = "Email Address ..." from the remarks.
A pseudonym matched to a label alias (case-insensitive) gives the actor_id. Real names are not printed (project rule:
actor without a real name); on screen: counts and the actor_id with e-mails of matched entries.
An alias shared by several actors is resolved by the number of the entry's pseudonyms assigned to each of them
(`[Prediction]`, own rule). Entries without a match also go to the output (empty actor_id) - these are sanctioned
actors outside the labels.
Output: ent_num, actor_id, matched_aliases, type, identifier, source.
"""

import csv
import os
import re
import sys
from collections import defaultdict

EMAIL = re.compile(r"Email Address\s+([^\s;,]+@[^\s;,]+)", re.I)
AKA_REMARKS = re.compile(r"a\.k\.a\.\s+'([^']+)'", re.I)
EMPTY = "-0-"


def read_rows(path):
    with open(path, encoding="utf-8", errors="replace", newline="") as f:
        for r in csv.reader(f):
            if r and r[0].strip().isdigit():
                yield [c.strip() for c in r]


def value(s):
    return "" if s.strip() == EMPTY else s.strip()


def remarks(folder, ents):
    """ent_num -> full remarks for the entries `ents`. SDN_COMMENTS.CSV continues the Remarks of SDN.CSV at an
    arbitrary character (also inside a word or an e-mail address), so the pieces are joined as they are: no
    separator, no stripping."""
    out = {}
    with open(os.path.join(folder, "SDN.CSV"), encoding="utf-8", errors="replace", newline="") as f:
        for r in csv.reader(f):
            if r and r[0].strip() in ents and len(r) >= 12:
                out[r[0].strip()] = "" if r[11].strip() == EMPTY else r[11]
    with open(os.path.join(folder, "SDN_COMMENTS.CSV"), encoding="utf-8", errors="replace", newline="") as f:
        for r in csv.reader(f):
            if r and r[0].strip() in out and len(r) >= 2:
                out[r[0].strip()] += r[1]
    return out


def cyber_entries(folder):
    """ent_num -> {'remarks': text, 'aka': set} for the CYBER programs."""
    entries = {}
    for r in read_rows(os.path.join(folder, "SDN.CSV")):
        if len(r) >= 12 and "CYBER" in r[3].upper():
            entries[r[0]] = {"remarks": "", "aka": set()}
    for ent, text in remarks(folder, set(entries)).items():
        entries[ent]["remarks"] = text
    for r in read_rows(os.path.join(folder, "ALT.CSV")):
        if r[0] in entries and len(r) >= 4 and value(r[3]):
            entries[r[0]]["aka"].add(value(r[3]))
    for e in entries.values():  # OFAC keeps pseudonyms ("weak aka") in the remarks: a.k.a. 'Mushroom'
        e["aka"] |= set(AKA_REMARKS.findall(e["remarks"]))
    return entries


def main():
    folder, aliases_file, out = sys.argv[1], sys.argv[2], sys.argv[3]
    alias_to_actor = defaultdict(set)
    with open(aliases_file, encoding="utf-8-sig", newline="") as f:
        for r in csv.DictReader(f):
            alias_to_actor[r["alias"].strip().lower()].add(r["actor_id"])
    entries = cyber_entries(folder)
    rows, with_email, matched = [], 0, 0
    for ent, e in sorted(entries.items(), key=lambda x: int(x[0])):
        emails = sorted({m.rstrip(".").lower() for m in EMAIL.findall(e["remarks"])})
        votes, hit = defaultdict(int), set()
        for a in e["aka"]:
            for actor in alias_to_actor.get(a.lower(), ()):
                votes[actor] += 1
                hit.add(a)
        # an alias shared by two actors (e.g. "Bentley"): the actor with the most pseudonyms of this entry wins
        actors = {a for a, g in votes.items() if g == max(votes.values())} if votes else set()
        with_email += bool(emails)
        matched += bool(actors)
        for m in emails:
            rows.append([ent, ";".join(sorted(actors)), ";".join(sorted(hit)), "email", m, f"OFAC SDN entry {ent}"])
        if actors:
            print(f"  entry {ent}: actor {sorted(actors)} (pseudonyms {sorted(hit)}), e-mails {len(emails)}: {emails}")
    print(
        f"CYBER entries: {len(entries)}, with an e-mail: {with_email}, matched to labels: {matched}, "
        f"e-mail rows: {len(rows)}"
    )
    with open(out, "w", encoding="utf-8", newline="") as f:
        csv.writer(f, lineterminator="\n").writerows(
            [["ent_num", "actor_id", "matched_aliases", "type", "identifier", "source"]] + rows
        )
    print(f"-> {out}")


if __name__ == "__main__":
    main()
