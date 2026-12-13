"""Split schemes of one evaluation unit into seed and test folds, and their validation — evaluation protocol v0 §4
(docs/evaluation_protocol.md); used by the fold generator darkties.evaluation.folds.

  - Role in a fold: seed | test | excluded. `excluded` = a labelled persona (other group, verdict "possible" when only
    "credible" are used, ambiguous block, block unused in the curve) — neither seed, nor test, nor negative.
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
  - Validation: a block is never seed and test in the same fold; in loo (and in every null repetition) every block is
    test exactly once.
"""

import hashlib
import itertools
import math

import numpy as np

from darkties.evaluation.label_blocks import ValidationError, components

FOLD_FIELDS = ["fold_id", "scheme", "persona", "role", "block", "seed_blocks"]


def unit_seed(seed, name):
    return int(hashlib.sha256(f"{seed}:{name}".encode()).hexdigest()[:16], 16)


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
