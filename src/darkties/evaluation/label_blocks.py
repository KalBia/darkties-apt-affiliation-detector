"""Labels joined with the persona matches, and the actor blocks of a forum — evaluation protocol v0 §3
(docs/evaluation_protocol.md); used by the fold generator darkties.evaluation.folds.

RULES
  - Unit = forum × group (`--unit group_id`) or forum × ATT&CK group (`--unit attck`; e.g. Conti and TrickBot =
    G0102) or forum × the whole positive class (`--unit class` — "APT personas in general",
    docs/feasibility_tests_2026-12.md §3; changes the question from "members of this group" to "personas of any group
    in the class" [Prediction: needs a team decision before it becomes the main test]). A label counts as a positive
    when tier ∈ --tiers, level (effective: L2 for category `collaboration`) ∈ --levels, group type ∈ --types,
    category ∈ --categories.
  - Group category (decision 7, protocol §3.1): `apt` — in the positive class with the level from the label;
    `collaboration` — in the class as L2 (collaboration, DP 1.1), regardless of the level in the label; `outside` —
    outside the class (skipped by default). No category column = every group `apt` (backward compatibility).
  - Block = connected component of the persona–actor graph on one forum (all personas of one person; a shared nick
    joins persons). A block belongs to unit G when EVERY one of its actors has a qualifying label in G; when only some
    do — ambiguous block, excluded (manifest). A unit needs ≥ --min-blocks blocks (Navlakha and Kingsford 2010:
    diseases with one gene cannot be validated).
  - Match verdict "excluded" = this account is not this person → an ordinary persona (may be a negative); an empty
    actor_id in a match = every actor with this pseudonym (shared nicks join actors).
"""

import csv
import re
from dataclasses import dataclass

from darkties.common.io import fail

VERDICTS = {"credible", "possible", "excluded"}
CATEGORIES = {"apt", "collaboration", "outside"}
# Unit names and fold ids feed RNG seeds (unit name → generator RNG; unit + fold_id → the random baseline's and the
# permutation tests' RNG), so renaming them changes every random draw downstream.
CLASS_UNIT = "class"


class ValidationError(ValueError):
    pass


def read_csv(path, required):
    with open(path, encoding="utf-8-sig", newline="") as f:
        r = csv.DictReader(f)
        fields = r.fieldnames or []
        missing = [k for k in required if k not in fields]
        if missing:
            fail(f"{path}: missing columns {missing} (present: {fields})")
        return [{k: (v or "").strip() for k, v in w.items()} for w in r]


def forum_of(persona):
    if ":" not in persona or not persona.split(":", 1)[0] or not persona.split(":", 1)[1]:
        raise ValidationError(f"persona {persona!r} is not of the form forum:nick")
    return persona.split(":", 1)[0]


def evidence_type(source):
    """Document type from the source column of seeds_v0.csv: court (indictment, complaint) | ofac | doj (press
    release) | other."""
    z = source.lower()
    if z.startswith(("indictment", "complaint")):
        return "court"
    if "ofac" in z:
        return "ofac"
    if "doj" in z:
        return "doj"
    return "other"


def document_id(source):
    """Document without page, paragraph and channel: "indictment N.D.Ohio 2023 (TrickBot) para. 58 p. 12; Exploit" →
    "indictment N.D.Ohio 2023 (TrickBot)"."""
    d = source.split(";")[0]
    d = re.sub(r"\s+para\.\s*\d+.*$", "", d)
    d = re.sub(r"\s+p\.\s*\d+.*$", "", d)
    return d.strip()


def components(edges, nodes):
    """Union-find: edges = pairs of nodes; returns a list of sets."""
    parent = {w: w for w in nodes}

    def root(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    for a, b in edges:
        ra, rb = root(a), root(b)
        if ra != rb:
            parent[rb] = ra
    groups = {}
    for w in nodes:
        groups.setdefault(root(w), set()).add(w)
    return list(groups.values())


@dataclass(frozen=True)
class Selection:
    """Which labels count as positives (RULES above) and the unit their groups are joined into."""

    unit: str
    tiers: frozenset
    levels: frozenset
    types: frozenset
    categories: frozenset

    def unit_of(self, group_id, groups):
        """Unit of a group: its ATT&CK identifier (or the group itself), the single class unit, or the group."""
        if self.unit == "attck":
            return groups[group_id]["attck"] or group_id
        if self.unit == "class":
            return CLASS_UNIT
        return group_id

    def qualifies(self, w, groups):
        """A label row is a positive: tier, effective level (L2 for category collaboration), group type, category."""
        gr = groups[w["group_id"]]
        level = "L2" if gr["category"] == "collaboration" else w["level"]
        return (
            w["tier"] in self.tiers
            and level in self.levels
            and gr["type"] in self.types
            and gr["category"] in self.categories
        )


@dataclass
class Labels:
    """Labels joined with the persona matches."""

    act_lab: dict  # actor -> its label rows
    act_gr: dict  # actor -> units of its qualifying labels
    persona_act: dict  # persona -> actors (all actors with the pseudonym, or the one named in the match)
    persona_verdict: dict  # persona -> verdict of the metadata review


def read_labels(labels_csv, groups_csv, matches_csv, sel):
    """Groups ({group_id: row}) and the labels joined with the persona matches; ValidationError on an inconsistency."""
    lab = read_csv(labels_csv, ["nick", "actor_id", "group_id", "level", "tier", "source"])
    groups = {g["group_id"]: g for g in read_csv(groups_csv, ["group_id", "type", "attck"])}
    mt = read_csv(matches_csv, ["nick", "persona", "verdict"])
    for g in groups.values():
        g.setdefault("category", "apt")  # no column = backward compatibility
        if g["category"] not in CATEGORIES:
            raise ValidationError(f"groups: {g['group_id']}: category {g['category']!r} not in {sorted(CATEGORIES)}")
    for w in lab:
        if w["group_id"] not in groups:
            raise ValidationError(f"labels: unknown group_id {w['group_id']!r}")
    nick_act, act_gr, act_lab = {}, {}, {}
    for w in lab:
        nick_act.setdefault(w["nick"].lower(), set()).add(w["actor_id"])
        act_lab.setdefault(w["actor_id"], []).append(w)
        if sel.qualifies(w, groups):
            act_gr.setdefault(w["actor_id"], set()).add(sel.unit_of(w["group_id"], groups))
    persona_act, persona_verdict = {}, {}
    for i, w in enumerate(mt, start=2):
        if w["verdict"] not in VERDICTS:
            raise ValidationError(f"matches row {i}: verdict {w['verdict']!r} not in {sorted(VERDICTS)}")
        forum_of(w["persona"])
        act = nick_act.get(w["nick"].lower())
        if not act:
            raise ValidationError(f"matches row {i}: pseudonym {w['nick']!r} is not in the labels")
        if w.get("actor_id"):
            if w["actor_id"] not in act:
                raise ValidationError(f"matches row {i}: actor {w['actor_id']!r} has no pseudonym {w['nick']!r}")
            act = {w["actor_id"]}
        p = w["persona"]
        if p in persona_verdict and persona_verdict[p] != w["verdict"]:
            raise ValidationError(f"matches: persona {p!r} with two different verdicts")
        persona_verdict[p] = w["verdict"]
        persona_act.setdefault(p, set()).update(act)
    return groups, Labels(act_lab, act_gr, persona_act, persona_verdict)


def actor_blocks(personas, persona_act):
    """Connected components of the persona–actor graph: [(personas, actors)]."""
    edges = [(p, ("A", x)) for p in personas for x in persona_act[p]]
    nodes = set(personas) | {("A", x) for p in personas for x in persona_act[p]}
    return [
        ({x for x in s if isinstance(x, str)}, {x[1] for x in s if isinstance(x, tuple)})
        for s in components(edges, nodes)
    ]


def group_blocks(g, block_gr, L, groups, sel):
    """Blocks of unit g ({block_id: description}) and the ambiguous components (only some actors labelled in g)."""
    blocks, ambiguous = {}, []
    for pers, act in sorted(block_gr, key=lambda t: min(t[0])):
        have = {x for x in act if g in L.act_gr.get(x, ())}
        if not have:
            continue
        if have != act:
            ambiguous.append(sorted(act))
            continue
        rows = [w for x in act for w in L.act_lab[x]]
        blocks[f"b{len(blocks) + 1:02d}"] = {
            "personas": pers,
            "actors": sorted(act),
            "groups": {
                w["group_id"] for w in rows if sel.qualifies(w, groups) and sel.unit_of(w["group_id"], groups) == g
            },
            "tier": "gold" if any(w["tier"] == "gold" for w in rows) else "silver",
            "evidence": {evidence_type(w["source"]) for w in rows},
            "documents": {document_id(w["source"]) for w in rows},
        }
    return blocks, ambiguous
