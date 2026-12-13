"""Fold generator: splits labels into seeds and test — evaluation protocol v0 (docs/evaluation_protocol.md §3–5).

Step 1 of 3: generator (this script, once, before any result) → method (darkties.ranking.baselines or a team
pipeline; gets only the seeds) → runner (darkties.evaluation.runner). Folds are frozen together with protocol v1
(manifest with checksums).

INPUTS
  --labels      seeds_v0.csv from darkties.labels.seeds (validated labels: nick, actor_id, group_id, level, tier,
                source, …). Actor = one person from the source, without a real name.
  --groups      labels_groups.csv (group_id, type, attck, optionally category; category: decision 7, protocol §3.1).
  --matches     CSV `nick,persona,verdict[,actor_id]` — match of a label pseudonym to an account on a corpus forum;
                persona = `forum:nick_on_forum`; verdict ∈ {credible, possible, excluded} (metadata review without post
                content, docs/feasibility_tests_2026-11.md §3 and docs/feasibility_tests_2026-12.md §2).
  --population / --population-graph forum=edge_list.csv — the forum's personas (candidates). Labelled personas outside
                the population are added to it (an account without interactions is still a forum persona) and counted
                in the manifest.

Parts (each module documents its rules and sources):
  darkties.evaluation.label_blocks   which labels are positives (--unit, --tiers, --levels, --types, --categories,
                                     --verdicts) and the actor blocks of a forum
  darkties.evaluation.fold_schemes   split schemes (--schemes: loo, block, curve, evidence, document, group, null) and
                                     the validation of the folds

OUTPUT (--out DIR)
  manifest.json                     parameters, sha256 of inputs and of the generator's modules, units (also
                                    rejected, with reason)
  <unit>/folds.csv                  fold_id, scheme, persona, role, block, seed_blocks
  <unit>/folds_null.csv             the same for null sets
  <unit>/population.csv             persona
  <unit>/blocks.csv                 block, persona, actors, groups, tier, evidence, documents
Validation before writing; error → exit code 2, nothing is written. The same --seed → identical files.

Usage:
    python -I -X utf8 -m darkties.evaluation.folds --labels data/seeds/seeds_v0.csv
        --groups data/seeds/labels_groups.csv --matches inputs/persona_matches.csv
        --population-graph antichat=data/azsecure/graphs/antichat_eve_b.csv --out data/folds [--unit attck]
"""

import argparse
import csv
import json
import os
import sys

import numpy as np

from darkties.common.io import fail, sha256_file
from darkties.evaluation import fold_schemes, label_blocks
from darkties.evaluation.fold_schemes import FOLD_FIELDS, build_unit, unit_seed, validate
from darkties.evaluation.label_blocks import (
    CATEGORIES,
    VERDICTS,
    Selection,
    ValidationError,
    actor_blocks,
    forum_of,
    group_blocks,
    read_labels,
    read_stripped,
)

SEED = 2026
SCHEMES_DEFAULT = ["loo", "block", "curve", "evidence", "document", "null"]
SCHEMES = SCHEMES_DEFAULT + ["group"]
CODE = [label_blocks.__file__, fold_schemes.__file__, __file__]  # modules whose checksums go into the manifest


def write_csv(path, fields, rows):
    with open(path, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields, lineterminator="\n")
        w.writeheader()
        w.writerows(rows)


def parse_args(argv):
    """Command line -> (arguments, selection of positives, accepted verdicts)."""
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
    categories = set(a.categories.split(","))
    if categories - CATEGORIES:
        fail(f"--categories: allowed {sorted(CATEGORIES)}")
    sel = Selection(
        unit=a.unit,
        tiers=frozenset(a.tiers.split(",")),
        levels=frozenset(a.levels.split(",")),
        types=frozenset(a.types.split(",")),
        categories=frozenset(categories),
    )
    return a, sel, verdicts_ok


def read_population(a):
    """{forum: personas} from --population files and --population-graph edge lists, and the sha256 of every input."""
    population = {}
    for s in a.population:
        for w in read_stripped(s, ["persona"]):
            population.setdefault(forum_of(w["persona"]), set()).add(w["persona"])
    inputs = {os.path.basename(x): sha256_file(x) for x in [a.labels, a.groups, a.matches] + a.population}
    for s in a.population_graph:
        if "=" not in s:
            raise ValidationError(f"--population-graph {s!r}: expected forum=path")
        forum, sc = s.split("=", 1)
        zb = population.setdefault(forum, set())
        for w in read_stripped(sc, ["source", "target"]):
            zb.add(f"{forum}:{w['source']}")
            zb.add(f"{forum}:{w['target']}")
        inputs[os.path.basename(sc)] = sha256_file(sc)
    return population, inputs


def build_units(a, sel, verdicts_ok, groups, L, population):
    """Every forum × unit: folds of the units with enough blocks (validated), the rejected units with the reason.
    Returns (manifest entries, rejected, {unit: (folds, null folds, population, blocks)})."""
    labelled = {}  # forum → labelled personas (credible + possible)
    for p, o in L.persona_verdict.items():
        if o != "excluded":
            labelled.setdefault(forum_of(p), set()).add(p)
    units, rejected, files = {}, [], {}
    for forum in sorted(set(labelled) | set(population)):
        personas_ok = sorted(p for p in labelled.get(forum, ()) if L.persona_verdict[p] in verdicts_ok)
        block_gr = actor_blocks(personas_ok, L.persona_act)
        all_g = sorted({g for _, act in block_gr for x in act for g in L.act_gr.get(x, ())})
        added = set(labelled.get(forum, ())) - population.get(forum, set())
        pop = population.get(forum, set()) | set(labelled.get(forum, ()))
        for g in all_g:
            name = f"{forum}__{g}"
            blocks, ambiguous = group_blocks(g, block_gr, L, groups, sel)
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
    return units, rejected, files


def write_units(out, files, units):
    """Files of every unit; their sha256 go into the unit's manifest entry."""
    for name, (folds, null, pop, blocks) in files.items():
        d = os.path.join(out, name)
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


def write_manifest(a, inputs, units, rejected):
    """manifest.json: parameters, sha256 of the inputs and of the generator's modules, units and rejected units."""
    manifest = {
        "parameters": {k: v for k, v in vars(a).items() if k not in ("out",)},
        "inputs_sha256": inputs,
        "code_sha256": {os.path.basename(p): sha256_file(os.path.abspath(p)) for p in CODE},
        "units": units,
        "rejected": rejected,
    }
    with open(os.path.join(a.out, "manifest.json"), "w", encoding="utf-8") as f:
        json.dump(manifest, f, ensure_ascii=False, indent=1, sort_keys=True)


def print_summary(units, rejected):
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


def main(argv=None):
    a, sel, verdicts_ok = parse_args(argv)
    try:
        groups, L = read_labels(a.labels, a.groups, a.matches, sel)
        population, inputs = read_population(a)
        units, rejected, files = build_units(a, sel, verdicts_ok, groups, L, population)
    except ValidationError as e:
        fail(str(e))
    os.makedirs(a.out, exist_ok=True)
    write_units(a.out, files, units)
    write_manifest(a, inputs, units, rejected)
    print_summary(units, rejected)
    return 0


if __name__ == "__main__":
    sys.exit(main())
