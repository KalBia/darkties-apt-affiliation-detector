"""Fold generator: splits labels into seeds and test — evaluation protocol v0 (docs/evaluation_protocol.md §3–5).

Step 1 of 3: generator (this script, once, before any result) → method (darkties.ranking.baselines or a team
pipeline; gets only the seeds) → runner (darkties.evaluation.runner). Folds are frozen together with protocol v1
(manifest with checksums).

INPUTS
  --labels      seeds_v0.csv from darkties.labels.seeds (validated labels: nick, actor_id, group_id, level, tier,
                source, …). Actor = one person from the source, without a real name.
  --groups      labels_groups.csv (group_id, type, attck, optionally category). Category (decision 7, protocol §3.1):
                `apt` — in the positive class with the level from the label; `collaboration` — in the class as L2
                (collaboration, DP 1.1), regardless of the level in the label; `outside` — outside the class (skipped
                by default, `--categories`). No column = every group `apt` (backward compatibility).
  --matches     CSV `nick,persona,verdict[,actor_id]` — match of a label pseudonym to an account on a corpus forum;
                persona = `forum:nick_on_forum`; verdict ∈ {credible, possible, excluded} (metadata review without post
                content, docs/feasibility_tests_2026-11.md §3 and docs/feasibility_tests_2026-12.md §2). Empty
                actor_id = every actor with this pseudonym (shared nicks join actors).
  --population / --population-graph forum=edge_list.csv — the forum's personas (candidates). Labelled personas outside
                the population are added to it (an account without interactions is still a forum persona) and counted
                in the manifest.

RULES (protocol §3–4; sources in the runner's docstring and in the protocol)
  - Unit = forum × group (`--unit group_id`) or forum × ATT&CK group (`--unit attck`; e.g. Conti and TrickBot =
    G0102) or forum × the whole positive class (`--unit class` — "APT personas in general",
    docs/feasibility_tests_2026-12.md §3; changes the question from "members of this group" to "personas of any group
    in the class" [Prediction: needs a team decision before it becomes the main test]). A label counts as a positive
    when tier ∈ --tiers, level (effective: L2 for category `collaboration`) ∈ --levels, group type ∈ --types,
    category ∈ --categories.
  - Block = connected component of the persona–actor graph on one forum (all personas of one person; a shared nick
    joins persons). A block belongs to unit G when EVERY one of its actors has a qualifying label in G; when only some
    do — ambiguous block, excluded (manifest). A unit needs ≥ --min-blocks blocks (Navlakha and Kingsford 2010:
    diseases with one gene cannot be validated).
  - Role in a fold: seed | test | excluded. `excluded` = a labelled persona (other group, verdict "possible" when only
    "credible" are used, ambiguous block, block unused in the curve) — neither seed, nor test, nor negative.
    Verdict "excluded" = this account is not this person → an ordinary persona (may be a negative).
  - Schemes:
      loo       leave one actor (block) out: one fold per block (Navlakha and Kingsford 2010; blocking —
                Picart-Armada et al. 2019);
      block     block cross-validation --cv-folds × --cv-reps (3 × 25, Picart-Armada et al. 2019), when blocks
                ≥ --block-min [Prediction: 10];
      curve     score vs number of seeds: for each test block, subsets 1 … m−2 of the other blocks (m−1 = loo),
                --curve-draws [Prediction: 10] different draws, or all of them when there are fewer
                (Kloumann and Kleinberg 2014 — the result depends on the number of seeds);
      evidence  seeds = blocks with a court document (indictment, complaint), test = blocks without one
                (Picart-Armada et al. 2019: another type of evidence); one fold, when both sides are non-empty;
      document  leave one "superblock" out: blocks joined by a shared document (co-defendants) [Prediction];
      group     leave one group out: superblocks = blocks joined by a shared group (an actor in two groups joins them,
                so there is no leakage); seeds from the other groups. Meaningful with --unit class (with group_id there
                is one superblock → 0 folds). Outside the default set of schemes (opt-in);
      null      null sets for the full permutation test: random unlabelled personas with the same block structure, each
                set through the whole loo (--null repetitions) [Prediction]; file folds_null.csv.

OUTPUT (--out DIR)
  manifest.json                     parameters, sha256 of inputs and of the script, units (also rejected, with reason)
  <unit>/folds.csv                  fold_id, scheme, persona, role, block, seed_blocks
  <unit>/folds_null.csv             the same for null sets
  <unit>/population.csv             persona
  <unit>/blocks.csv                 block, persona, actors, groups, tier, evidence, documents
Validation before writing (a block is never seed and test at the same time; in loo every block is test exactly once);
error → exit code 2, nothing is written. The same --seed → identical files.

Usage:
    python -I -X utf8 -m darkties.evaluation.folds --labels data/seeds/seeds_v0.csv
        --groups data/seeds/labels_groups.csv --matches inputs/persona_matches.csv
        --population-graph antichat=data/azsecure/graphs/antichat_eve_b.csv --out data/folds [--unit attck]
"""

import argparse
import csv
import hashlib
import itertools
import json
import math
import os
import re
import sys

import numpy as np

from darkties.common.io import fail, sha256_file

SEED = 2026
VERDICTS = {"credible", "possible", "excluded"}
CATEGORIES = {"apt", "collaboration", "outside"}
SCHEMES_DEFAULT = ["loo", "block", "curve", "evidence", "document", "null"]
SCHEMES = SCHEMES_DEFAULT + ["group"]
FOLD_FIELDS = ["fold_id", "scheme", "persona", "role", "block", "seed_blocks"]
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


def unit_seed(seed, name):
    return int(hashlib.sha256(f"{seed}:{name}".encode()).hexdigest()[:16], 16)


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


def validate(folds, unit_blocks, loo_schemes=("loo",)):
    """folds: list of FOLD_FIELDS rows of one unit. Raises ValidationError on leakage or a bad structure."""
    by_fold = {}
    for w in folds:
        by_fold.setdefault(w["fold_id"], []).append(w)
    test_loo = {}
    for fid, ws in by_fold.items():
        roles = {}
        for w in ws:
            if w["persona"] in roles:
                raise ValidationError(f"{fid}: persona in two rows (roles {roles[w['persona']]} and {w['role']})")
            roles[w["persona"]] = w["role"]
        seed_b = {w["block"] for w in ws if w["role"] == "seed"}
        test_b = {w["block"] for w in ws if w["role"] == "test"}
        if not seed_b or not test_b:
            raise ValidationError(f"{fid}: no seeds or no test")
        if seed_b & test_b:
            raise ValidationError(f"{fid}: block {sorted(seed_b & test_b)} both seed and test (leakage)")
        if len({w["scheme"] for w in ws}) != 1:
            raise ValidationError(f"{fid}: several schemes in one fold")
        if ws[0]["scheme"] in loo_schemes:
            for b in test_b:
                test_loo[b] = test_loo.get(b, 0) + 1
    if any(w["scheme"] in loo_schemes for w in folds):
        bad = {b: test_loo.get(b, 0) for b in unit_blocks if test_loo.get(b, 0) != 1}
        if bad:
            raise ValidationError(f"loo: blocks are not test exactly once: {bad}")


def fold_rows(fid, scheme, blocks, seed_b, test_b, excl):
    out = []
    for b in sorted(seed_b):
        out += [
            dict(fold_id=fid, scheme=scheme, persona=p, role="seed", block=b, seed_blocks=len(seed_b))
            for p in sorted(blocks[b]["personas"])
        ]
    for b in sorted(test_b):
        out += [
            dict(fold_id=fid, scheme=scheme, persona=p, role="test", block=b, seed_blocks=len(seed_b))
            for p in sorted(blocks[b]["personas"])
        ]
    out += [
        dict(fold_id=fid, scheme=scheme, persona=p, role="excluded", block="", seed_blocks=len(seed_b))
        for p in sorted(excl)
    ]
    return out


def build_unit(blocks, excl_fixed, unlabelled_population, rng, a):
    """blocks: {block_id: {personas, evidence, documents, …}}; returns (folds, folds_null, info)."""
    ids = sorted(blocks)
    m = len(ids)
    folds, info = [], {}
    sch = set(a.schemes)
    if "loo" in sch:
        for b in ids:
            folds += fold_rows(f"loo_{b}", "loo", blocks, set(ids) - {b}, {b}, excl_fixed)
        info["loo"] = m
    if "block" in sch and m >= a.block_min:
        n = 0
        for r in range(1, a.cv_reps + 1):
            order = rng.permutation(m)
            for k, part in enumerate(np.array_split(order, a.cv_folds), start=1):
                test_b = {ids[i] for i in part}
                folds += fold_rows(f"cv_r{r:02d}_f{k}", "block", blocks, set(ids) - test_b, test_b, excl_fixed)
                n += 1
        info["block"] = n
    if "curve" in sch and m >= 3:
        n = 0
        for b in ids:
            others = [x for x in ids if x != b]
            for s in range(1, m - 1):
                total = math.comb(len(others), s)
                if total <= a.curve_draws:
                    choices = [set(c) for c in itertools.combinations(others, s)]
                else:
                    seen, choices = set(), []
                    while len(choices) < a.curve_draws:
                        c = tuple(sorted(rng.choice(len(others), s, replace=False).tolist()))
                        if c not in seen:
                            seen.add(c)
                            choices.append({others[i] for i in c})
                for ci, z in enumerate(choices, start=1):
                    unused = set().union(*(blocks[x]["personas"] for x in others if x not in z))
                    folds += fold_rows(f"curve_{b}_s{s}_l{ci:02d}", "curve", blocks, z, {b}, excl_fixed | unused)
                    n += 1
        info["curve"] = n
    if "evidence" in sch:
        court = {b for b in ids if "court" in blocks[b]["evidence"]}
        if court and set(ids) - court:
            folds += fold_rows("evidence", "evidence", blocks, court, set(ids) - court, excl_fixed)
            info["evidence"] = 1
        else:
            info["evidence"] = 0
    if "document" in sch:
        edges = [(x, y) for x, y in itertools.combinations(ids, 2) if blocks[x]["documents"] & blocks[y]["documents"]]
        sup = sorted((sorted(s) for s in components(edges, ids)), key=lambda s: s[0])
        if len(sup) >= 2:
            for k, s in enumerate(sup, start=1):
                folds += fold_rows(f"document_{k:02d}", "document", blocks, set(ids) - set(s), set(s), excl_fixed)
            info["document"] = len(sup)
        else:
            info["document"] = 0
    if "group" in sch:
        edges = [(x, y) for x, y in itertools.combinations(ids, 2) if blocks[x]["groups"] & blocks[y]["groups"]]
        sup = sorted((sorted(s) for s in components(edges, ids)), key=lambda s: s[0])
        if len(sup) >= 2:
            for k, s in enumerate(sup, start=1):
                folds += fold_rows(f"group_{k:02d}", "group", blocks, set(ids) - set(s), set(s), excl_fixed)
            info["group"] = len(sup)
        else:
            info["group"] = 0
    null = []
    if "null" in sch and a.null > 0:
        sizes = [len(blocks[b]["personas"]) for b in ids]
        pool = sorted(unlabelled_population)
        if len(pool) < sum(sizes):
            raise ValidationError("too few unlabelled personas for null sets")
        excl_z = excl_fixed | set().union(*(blocks[b]["personas"] for b in ids))
        for r in range(1, a.null + 1):
            draw = rng.choice(len(pool), sum(sizes), replace=False)
            zb, pos = {}, 0
            for b, n in zip(ids, sizes, strict=True):
                zb[b] = {"personas": {pool[i] for i in draw[pos : pos + n]}}
                pos += n
            for b in ids:
                null += fold_rows(f"null{r:04d}_{b}", "null", zb, set(ids) - {b}, {b}, excl_z)
        info["null"] = a.null
    return folds, null, info


def write_csv(path, fields, rows):
    with open(path, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields, lineterminator="\n")
        w.writeheader()
        w.writerows(rows)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--labels", required=True)
    ap.add_argument("--groups", required=True)
    ap.add_argument("--matches", required=True)
    ap.add_argument("--population", action="append", default=[])
    ap.add_argument("--population-graph", action="append", default=[])
    ap.add_argument("--out", required=True)
    ap.add_argument("--unit", choices=["group_id", "attck", "class"], default="group_id")
    ap.add_argument("--verdicts", default="credible")
    ap.add_argument("--tiers", default="gold,silver")
    ap.add_argument("--levels", default="L3")
    ap.add_argument("--types", default="financial,state,mixed")
    ap.add_argument("--categories", default="apt,collaboration")
    ap.add_argument("--schemes", default=",".join(SCHEMES_DEFAULT))
    ap.add_argument("--min-blocks", type=int, default=2)
    ap.add_argument("--block-min", type=int, default=10)
    ap.add_argument("--cv-folds", type=int, default=3)
    ap.add_argument("--cv-reps", type=int, default=25)
    ap.add_argument("--curve-draws", type=int, default=10)
    ap.add_argument("--null", type=int, default=1000)
    ap.add_argument("--seed", type=int, default=SEED)
    a = ap.parse_args(argv)
    a.schemes = [s for s in a.schemes.split(",") if s]
    if set(a.schemes) - set(SCHEMES):
        fail(f"unknown schemes {sorted(set(a.schemes) - set(SCHEMES))}")
    verdicts_ok = set(a.verdicts.split(","))
    if verdicts_ok - (VERDICTS - {"excluded"}):
        fail("--verdicts: allowed credible, possible")
    tiers, levels, types = set(a.tiers.split(",")), set(a.levels.split(",")), set(a.types.split(","))
    categories = set(a.categories.split(","))
    if categories - CATEGORIES:
        fail(f"--categories: allowed {sorted(CATEGORIES)}")

    lab = read_csv(a.labels, ["nick", "actor_id", "group_id", "level", "tier", "source"])
    groups = {g["group_id"]: g for g in read_csv(a.groups, ["group_id", "type", "attck"])}
    mt = read_csv(a.matches, ["nick", "persona", "verdict"])
    try:
        for g in groups.values():
            g.setdefault("category", "apt")  # no column = backward compatibility
            if g["category"] not in CATEGORIES:
                raise ValidationError(
                    f"groups: {g['group_id']}: category {g['category']!r} not in {sorted(CATEGORIES)}"
                )
        for w in lab:
            if w["group_id"] not in groups:
                raise ValidationError(f"labels: unknown group_id {w['group_id']!r}")

        def key(g):
            """Unit of the group g: its ATT&CK identifier (or g), the single class unit, or g itself."""
            if a.unit == "attck":
                return groups[g]["attck"] or g
            if a.unit == "class":
                return CLASS_UNIT
            return g

        def qualifies(w):
            gr = groups[w["group_id"]]
            level = "L2" if gr["category"] == "collaboration" else w["level"]
            return w["tier"] in tiers and level in levels and gr["type"] in types and gr["category"] in categories

        nick_act, act_gr, act_lab = {}, {}, {}
        for w in lab:
            nick_act.setdefault(w["nick"].lower(), set()).add(w["actor_id"])
            act_lab.setdefault(w["actor_id"], []).append(w)
            if qualifies(w):
                act_gr.setdefault(w["actor_id"], set()).add(key(w["group_id"]))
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

        population = {}
        for s in a.population:
            for w in read_csv(s, ["persona"]):
                population.setdefault(forum_of(w["persona"]), set()).add(w["persona"])
        inputs = {os.path.basename(x): sha256_file(x) for x in [a.labels, a.groups, a.matches] + a.population}
        for s in a.population_graph:
            if "=" not in s:
                raise ValidationError(f"--population-graph {s!r}: expected forum=path")
            forum, sc = s.split("=", 1)
            zb = population.setdefault(forum, set())
            for w in read_csv(sc, ["source", "target"]):
                zb.add(f"{forum}:{w['source']}")
                zb.add(f"{forum}:{w['target']}")
            inputs[os.path.basename(sc)] = sha256_file(sc)

        labelled = {}  # forum → labelled personas (credible + possible)
        for p, o in persona_verdict.items():
            if o != "excluded":
                labelled.setdefault(forum_of(p), set()).add(p)
        units, rejected, files = {}, [], {}
        for forum in sorted(set(labelled) | set(population)):
            personas_ok = sorted(p for p in labelled.get(forum, ()) if persona_verdict[p] in verdicts_ok)
            edges = [(p, ("A", x)) for p in personas_ok for x in persona_act[p]]
            nodes = set(personas_ok) | {("A", x) for p in personas_ok for x in persona_act[p]}
            comps = [s for s in components(edges, nodes)]
            block_gr = []
            for s in comps:
                pers = {x for x in s if isinstance(x, str)}
                act = {x[1] for x in s if isinstance(x, tuple)}
                block_gr.append((pers, act))
            all_g = sorted({g for _, act in block_gr for x in act for g in act_gr.get(x, ())})
            added = set(labelled.get(forum, ())) - population.get(forum, set())
            pop = population.get(forum, set()) | set(labelled.get(forum, ()))
            for g in all_g:
                name = f"{forum}__{g}"
                blocks, ambiguous = {}, []
                for pers, act in sorted(block_gr, key=lambda t: min(t[0])):
                    have = {x for x in act if g in act_gr.get(x, ())}
                    if not have:
                        continue
                    if have != act:
                        ambiguous.append(sorted(act))
                        continue
                    rows = [w for x in act for w in act_lab[x]]
                    blocks[f"b{len(blocks) + 1:02d}"] = {
                        "personas": pers,
                        "actors": sorted(act),
                        "groups": {w["group_id"] for w in rows if qualifies(w) and key(w["group_id"]) == g},
                        "tier": "gold" if any(w["tier"] == "gold" for w in rows) else "silver",
                        "evidence": {evidence_type(w["source"]) for w in rows},
                        "documents": {document_id(w["source"]) for w in rows},
                    }
                if len(blocks) < a.min_blocks:
                    rejected.append(
                        {
                            "unit": name,
                            "reason": f"blocks {len(blocks)} < {a.min_blocks}",
                            "ambiguous_blocks": ambiguous,
                            "block_groups": sorted(set().union(set(), *(b["groups"] for b in blocks.values()))),
                        }
                    )
                    continue
                used = set().union(*(b["personas"] for b in blocks.values()))
                excl = set(labelled.get(forum, ())) - used
                rng = np.random.default_rng(unit_seed(a.seed, name))
                folds, null, info = build_unit(blocks, excl, pop - set(labelled.get(forum, ())), rng, a)
                validate(folds, list(blocks))
                reps = {}
                for w in null:  # every null repetition is a full loo — validated separately
                    reps.setdefault(w["fold_id"].split("_")[0], []).append(w)
                for ws in reps.values():
                    validate(ws, list(blocks), loo_schemes=("null",))
                units[name] = {
                    "forum": forum,
                    "group": g,
                    "blocks": len(blocks),
                    "block_groups": sorted(set().union(*(b["groups"] for b in blocks.values()))),
                    "positive_personas": len(used),
                    "excluded": len(excl),
                    "population": len(pop),
                    "added_to_population": len(added & pop),
                    "ambiguous_blocks": ambiguous,
                    "folds": info,
                }
                files[name] = (folds, null, sorted(pop), blocks)
    except ValidationError as e:
        fail(str(e))

    os.makedirs(a.out, exist_ok=True)
    for name, (folds, null, pop, blocks) in files.items():
        d = os.path.join(a.out, name)
        os.makedirs(d, exist_ok=True)
        write_csv(os.path.join(d, "folds.csv"), FOLD_FIELDS, folds)
        if null:
            write_csv(os.path.join(d, "folds_null.csv"), FOLD_FIELDS, null)
        write_csv(os.path.join(d, "population.csv"), ["persona"], [{"persona": p} for p in pop])
        write_csv(
            os.path.join(d, "blocks.csv"),
            ["block", "persona", "actors", "groups", "tier", "evidence", "documents"],
            [
                {
                    "block": b,
                    "persona": p,
                    "actors": "|".join(v["actors"]),
                    "groups": "|".join(sorted(v["groups"])),
                    "tier": v["tier"],
                    "evidence": "|".join(sorted(v["evidence"])),
                    "documents": "|".join(sorted(v["documents"])),
                }
                for b, v in sorted(blocks.items())
                for p in sorted(v["personas"])
            ],
        )
        for f in ["folds.csv", "population.csv", "blocks.csv"] + (["folds_null.csv"] if null else []):
            units[name].setdefault("sha256", {})[f] = sha256_file(os.path.join(d, f))
    manifest = {
        "parameters": {k: v for k, v in vars(a).items() if k not in ("out",)},
        "inputs_sha256": inputs,
        "script_sha256": sha256_file(os.path.abspath(__file__)),
        "units": units,
        "rejected": rejected,
    }
    with open(os.path.join(a.out, "manifest.json"), "w", encoding="utf-8") as f:
        json.dump(manifest, f, ensure_ascii=False, indent=1, sort_keys=True)
    print(f"units: {len(units)}; rejected: {len(rejected)}")
    for n, j in sorted(units.items()):
        print(
            f"  {n}: blocks {j['blocks']}, positive personas {j['positive_personas']}, population {j['population']},"
            f" groups {j['block_groups']}, folds {j['folds']}"
        )
    for o in rejected:
        print(
            f"  rejected {o['unit']}: {o['reason']}"
            + (f"; groups {o['block_groups']}" if o["block_groups"] else "")
            + (f"; ambiguous {o['ambiguous_blocks']}" if o["ambiguous_blocks"] else "")
        )
    return 0


if __name__ == "__main__":
    sys.exit(main())
