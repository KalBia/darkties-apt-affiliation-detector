# DarkTies — feasibility tests, part 2 (2026-11-26 … 28): evaluation tooling, robustness of E6, protocol

*Status: exploratory feasibility work before implementation (not results for H1–H5). Part 1:
[`feasibility_tests_2026-11.md`](feasibility_tests_2026-11.md). Protocol draft: [`evaluation_protocol.md`](evaluation_protocol.md).
Reproduction: [`reproduction.md`](reproduction.md) — every number below is produced by a step of `src/darkties/reproduce.py`
(step names in brackets, e.g. `[e6_robustness]`).*

## Summary

1. **Labels are stored as three linked tables** (groups, actors, aliases) with validation, and now include the U.S.
   Treasury (OFAC) sanctions against TrickBot members: 214 pseudonyms, 164 actors (69 from the hand-made table plus the
   automatically added Infraud and GozNym seeds, one actor each), 19 groups (part 1, §3).
2. **One evaluation module for all experiments** (`src/darkties/evaluation/metrics.py`): top-k precision, AP, nDCG and AUC, with ties
   handled as the average over all orderings (McSherry & Najork 2008), label-permutation tests, worst-case label noise
   and matched non-affiliated personas (Stuart 2010) — the outcomes named for H1 in the proposal.
3. **E6 is robust to one of its two unsourced assumptions, not to the other.** Role-dependent visibility of ties does
   not change the conclusions. Mapping group hubs onto forum hubs does: with 20% of ties visible, the four central
   seeds named by DOJ give top-50 precision ≈ 0.2 instead of 0.84–0.88 — no better than five random seeds.
4. **With 10–25% wrong seeds (E6 part 2) the conclusions survive** (top-50 precision drops by 0.01–0.17). PPR α = 0.5
   beats the shortest-path baseline in 184 of 240 paired comparisons and loses 14. The shortest-path baseline collapses
   when the wrong seed is a forum hub.
5. **A written evaluation protocol (v0) and the tools to execute it**: a fold generator (leave one *actor* out,
   following the network-propagation literature), reference rankings and a runner. **On AZSecure no E2b evaluation
   unit exists today**: no group has two labelled actors on the same forum.
6. **E6 through the protocol:** if the whole Conti group were on a forum, the E2b protocol would detect it in 99–100%
   of repetitions. If only 30 members were there, an evaluation unit would exist in 51–68% of repetitions and the test
   would succeed in 20–69%. **Feasibility of E2b is decided by the number of labelled actors per forum, not by the
   method.**
7. **Degree alone reaches a significant AUC in every whole-group repetition.** AUC therefore cannot be the headline
   metric: a significant AUC does not separate affiliation from activity.

## 1. Labels as three linked tables, OFAC sanctions

**Why.** The flat seed list (one row per pseudonym, source and forum as free text) could not express that several
pseudonyms belong to one person. That is level L1 of the proposal's construct. It also could not select seeds by forum
or group type, and it had no validation: a real name once slipped into a free-text column. The question
"is the way we store labels scalable?" led to the change.

**What.**
- `inputs/labels_groups.csv`: group id, name, type (`financial` / `state` / `mixed`), ATT&CK id.
- `inputs/labels_actors.csv`: one row per person, **no real names**.
- `inputs/labels_aliases.csv`: alias, actor, group, level, tier, channel, document, page, public date.
- `src/darkties/labels/seeds.py` validates columns, allowed values, links between the tables and duplicates. It optionally
  checks against a local list of names that must not appear in descriptive columns; that list is never in the
  repository. It writes the flat seed list used by the analyses `[seeds]`.

**OFAC.** The sanctions releases of 2023-02-09 and 2023-09-07 give official aliases of TrickBot members (+19 aliases,
+10 persons). Both releases state that members of the group are associated with Russian intelligence services. This
is an argument for the team's open definition of "APT". One alias ("Bentley") is attributed to **two different
persons** in the two releases. A pseudonym therefore does not identify a person, and the fold generator (§6) has to
handle such cases.

## 2. One evaluation module (`src/darkties/evaluation/metrics.py`)

**Why.** E2b, E3, E4a, E4b, E5 and E6 all score a ranking of personas against labels. Before this step, every script
computed its own metrics. One module gives one definition of each metric. It is also the interface for the other two
work packages: a pipeline only has to write `persona,score`, one row per persona, higher = more likely affiliated.

**Design and sources.**
- **Metrics of the proposal (§4.2.2):**
  - precision among the top 10/50/200;
  - average precision (area under the PR curve);
  - nDCG;
  - AUC.
- **Ties** are real here (PPR = 0 outside the seeds' component; personas without a score are placed last). Every metric
  is computed as the **average over all orderings consistent with the scores** (McSherry & Najork, ECIR 2008: P@k
  p. 417, AP p. 418, nDCG p. 420), AP in closed form per tie group.
  - scikit-learn's AP handles ties differently (one precision for the whole tie group), so it is not the reference
    when there are ties.
  - This mattered. With scikit-learn-style AP, "remove the highest-ranked positives" was *not* the worst case of label
    noise in 420 of 4,634 small examples with ties. With the tie-averaged AP it is the exact worst case for all four
    metrics (0 exceptions in 4,634 + 4,666 brute-force examples).
- **Significance:** label permutation test (the proposal's "repeatedly shuffle the labels"), one-sided,
  p = (b+1)/(m+1) (Phipson & Smyth 2010), 10,000 permutations.
- **Worst-case label noise** (proposal §4.1, §4.6): ceil(f·m) positives with the highest scores are treated as wrong
  labels.
- **Matched non-affiliated personas** (H1: "receive higher affiliation scores than matched non-affiliated personas"):
  - greedy 1:5 matching without replacement on log(1 + post count, tenure);
  - Mahalanobis distance with the covariance of the negative pool (Stuart, Statistical Science 2010, pp. 7–9);
  - balance diagnostics: standardised mean difference < 0.25 and variance ratio 0.5–2 (Rubin 2001, via Stuart p. 12).
- **Caveat:** unlabelled personas are treated as negatives although some may be affiliated, so AUC and PR values are
  underestimates (Jain, White & Radivojac, AAAI 2017). We report them uncorrected, as conservative values.

**How it was tested** (`tests/test_metrics.py`, `[tests_ranking_metrics]`, ~10 s):
- AP without ties, and nDCG and AUC with ties, equal scikit-learn 1.6.1 to 1e-12;
- every metric with ties equals the average over a full enumeration of orderings;
- worst-case noise equals the brute-force minimum (1,500 cases);
- p-values of random rankings are approximately uniform;
- the matched-negative balance check works;
- the command line rejects bad input with exit code 2;
- two deliberate mutations are caught: AP + 1e-6, and scikit-learn-style AP with ties.

## 3. E6 robustness: two assumptions without a source (part 1 §6) `[e6_*_activity, e6_*_role, e6_robustness]`

**Why.** Part 1 injected the Conti structure under two assumptions nobody has measured:
- members are mapped onto *random* forum personas;
- every private-chat tie is visible on the forum with the *same* probability q.

A conclusion that depends on an arbitrary choice must be shown under alternatives.

**Design** (`src/darkties/experiments/e6/injection.py`, arguments 7–8; default run unchanged — identical rows to part 1).
- **Activity mapping (`activity`).** The i-th most connected Conti member goes to a random persona of the i-th degree
  quantile of the forum, so group hubs land on forum hubs. This is the extreme case of full rank agreement — an upper
  bound on the effect, not a realistic value.
- **Role-dependent visibility (`rp` / `rm`).** A tie is visible with p = min(1, c·w), where w = √(deg_u · deg_v) in the
  Conti graph (rp: ties of central members visible more often) or 1/w (rm: less often). c is found by bisection, so that
  the mean visibility equals q. The expected number of visible ties therefore stays the same as in the base run.
- **Runs:** 100 repetitions per configuration, RuTor and AntiChat.
- **Analysis** (`src/darkties/experiments/e6/robustness.py`), with four questions fixed before looking at the results:
  - W1: level relative to the base run;
  - W2: paired PPR vs shortest path, Holm over the 384 tests of the family;
  - W3: degree artefact;
  - W4: seed centrality.

**Commands** (example; all in `src/darkties/reproduce.py`):
```
uv run python -I -X utf8 -m darkties.experiments.e6.injection <data>/azsecure/graphs/rutor_eve_b.csv <data>/conti/conti_edges.csv <data>/seeds/seeds_v0.csv <data>/seeds/conti_roles_doj.txt <data>/conti/e6_rutor_activity.csv 100 activity
uv run python -I -X utf8 -m darkties.experiments.e6.injection <same inputs> <data>/conti/e6_rutor_role.csv 100 random rp0.5,rp0.2,rp0.1,rm0.5,rm0.2,rm0.1
uv run python -I -X utf8 -m darkties.experiments.e6.robustness <data>/conti/e6_robustness.txt --base <data>/conti/e6_rutor.csv <data>/conti/e6_antichat.csv --variants <the four variant files>
```

**Results** (top-50 precision of PPR α = 0.5; from `e6_robustness.txt`):

| Seeds, visibility | RuTor activity | AntiChat activity | RuTor rp / rm | AntiChat rp / rm | base RuTor / AntiChat |
|---|---|---|---|---|---|
| 4 DOJ (roles), q = 1.0 | 0.79 | 0.88 | — | — | 0.97 / 1.00 |
| 4 DOJ (roles), q = 0.5 | 0.51 | 0.56 | 0.97 / 0.89 | 1.00 / 0.94 | 0.95 / 0.99 |
| 4 DOJ (roles), q = 0.2 | **0.22** | **0.20** | 0.89 / 0.72 | 0.92 / 0.75 | 0.84 / 0.88 |
| 4 DOJ (roles), q = 0.1 | 0.09 | 0.08 | 0.77 / 0.48 | 0.79 / 0.47 | 0.67 / 0.71 |
| 5 random, q = 0.2 | 0.17 | 0.16 | 0.25 / 0.30 | 0.31 / 0.35 | 0.27 / 0.29 |

- **Role-dependent visibility does not change the conclusions.** PPR (both variants) never lost to shortest path.
- **Hubs-on-hubs removes the advantage of central seeds** under low visibility. Part 1's "seed quality matters more
  than seed count" holds only if central group members are not also forum hubs. A likely mechanism (not measured): a
  hub persona has hundreds of non-group neighbours on the forum, so the random walk from it spreads out.
- **PPR α = 0.5 is robust:** it was worse than shortest path in 2 of 192 comparisons, by 0.03–0.04. **PPR/degree is
  not:** under the activity mapping it was worse in 40 of 96 comparisons, because the normalisation penalises members
  who are forum hubs.
- No degree artefact appeared: degree's top-50 precision was ≤ 0.10 everywhere.
- Seed centrality still correlates with the result (Spearman ρ 0.31–0.76 across variants).

## 4. E6 part 2: wrong seeds `[e6_noise_*, e6_seed_noise]`

**Why.** Proposal §4.6: "every conclusion must survive a worst-case analysis in which a fixed fraction of the labels is
assumed to be incorrect". The proposal gives no fraction, and §2 covers only the evaluation side. Wrong labels also
enter as **seeds**, for example when a handle is reused by a different person (proposal §4.1).

**Design** (`src/darkties/experiments/e6/seed_noise.py`, analysis `src/darkties/experiments/e6/seed_noise_analysis.py`).
- **Noise model** after Huang, Li, Candan & Sapino (ASONAM 2014): a seed set with a share of wrong seeds; they use
  0/10/20%.
- **Levels used here:** f = 0.1 / 0.2 / 0.4, with r = ceil(f·k) wrong seeds. With 4–5 seeds one wrong seed is already
  20–25%.
- **Two variants**, because the worst case is not known in advance:
  - *random → random*: randomly chosen seeds are replaced by random non-members;
  - *central → hub*: the most central seeds are replaced by forum hubs (top 1% by degree).

  "Worst" is the lower of the two.
- The noise-free result is computed in the same repetitions (paired). Settings as in E6: whole group, both mappings,
  q = 1.0 / 0.5 / 0.2, 100 repetitions.

**Commands:**
```
uv run python -I -X utf8 -m darkties.experiments.e6.seed_noise <data>/azsecure/graphs/rutor_eve_b.csv <data>/conti/conti_edges.csv <data>/seeds/seeds_v0.csv <data>/seeds/conti_roles_doj.txt <data>/conti/e6_noise_rutor_random.csv 100 random
uv run python -I -X utf8 -m darkties.experiments.e6.seed_noise_analysis <data>/conti/e6_noise_analysis.txt <the four e6_noise_*.csv files>
```

**Results** (top-50 precision of PPR α = 0.5, no noise → worse variant; from `e6_noise_analysis.txt`):

| Seeds, q, wrong seeds | RuTor random | AntiChat random | RuTor activity | AntiChat activity |
|---|---|---|---|---|
| 4 DOJ, q = 1.0, 1 (25%) | 0.97 → 0.87 | 1.00 → 0.90 | 0.80 → 0.63 | 0.88 → 0.72 |
| 4 DOJ, q = 0.2, 1 (25%) | 0.83 → 0.74 | 0.88 → 0.81 | 0.22 → 0.16 | 0.20 → 0.13 |
| 4 DOJ, q = 0.2, 2 (50%) | 0.83 → 0.63 | 0.88 → 0.67 | 0.22 → 0.11 | 0.20 → 0.07 |
| 5 random, q = 0.5, 1 (20%) | 0.48 → 0.34 | 0.53 → 0.40 | 0.35 → 0.27 | 0.40 → 0.29 |
| 5 random, q = 0.2, 2 (40%) | 0.29 → 0.10 | 0.34 → 0.13 | 0.16 → 0.08 | 0.14 → 0.05 |

- **At the noise levels of the literature (10–25%) the conclusions survive.** The drop is 0.01–0.17. "Better than
  random" holds in ≥ 96% of repetitions at q ≥ 0.5. At 40–50% wrong seeds the drop reaches 0.39.
- **Which variant is worse depends on the seeds.** For the central DOJ seeds it is random → random (a random persona
  pulls PPR mass to its own neighbourhood). For random seeds it is central → hub (the one central seed that carries the
  result is lost). Both models are needed.
- **PPR α = 0.5 vs shortest path under noise:** better in 184 of 240 comparisons, worse in 14. All 14 losses are DOJ
  seeds in the random → random variant. Shortest path collapses when a hub is a wrong seed: 10 random seeds, RuTor,
  q = 1.0, 2 wrong — 0.48 → 0.11, against 0.63 → 0.50 for PPR. A hub is at distance 1 from hundreds of non-members.

## 5. Evaluation protocol v0 (`docs/evaluation_protocol.md`)

**Why.** Proposal §4.1: "The evaluation protocol is written down and frozen before the final runs, so that no design
choice can be tuned to the answers it produces". With 3–10 known positives per forum, every free choice can move the
result: metric, k, seed/test split, PPR variant, noise fraction, forum.

**How.** Two stages:
- **v0 (now):** everything that can be fixed without the target data;
- **v1 (before the final runs):** concrete forums, label checksums, commit; frozen by a tag, with a deviation log.

Every choice cites a source or is marked *[proposal]* or *[DECISION]* for the team. The protocol covers E1, E2b and E6,
and the parts shared with E3, E4a, E4b and E5. The main points are explained in §6–§9 below.

## 6. Splitting labels into seeds and test positives

**Why it is the critical choice.** Seeds are inputs of the method; a positive used for evaluation must not be a seed.
With a handful of positives, a fixed split leaves almost nothing to test.

**Literature** (the closest analogue is disease-gene prioritisation by random walks from a few known genes):
- Navlakha & Kingsford (Bioinformatics 2010): leave-one-out with ~4.6 genes per disease; diseases with one gene are
  discarded because they cannot be validated.
- Picart-Armada et al. (PLOS Comput. Biol. 2019): when positives form dense clusters, ordinary cross-validation puts one
  cluster on both sides of the split and inflates propagation methods (top-20 hits ~12 → < 4.5 after correction). The
  remedies are block CV (a whole cluster in one fold) and 3 folds × 25 repetitions. Seeds from another type of evidence
  give much lower results.
- Kloumann & Kleinberg (KDD 2014, abstract only): results depend on the number of seeds and their degrees.
- Kloumann, Ugander & Kleinberg (PNAS 2017): recall on the held-out members of the block.

**Our transfer** *[proposal]*.
- The cluster is **one actor**: all personas of one person. If one alias were a seed and another alias of the same
  person a test positive, the ranking would measure identity linkage (L1), not membership (L3).
- **Main scheme:** leave one actor out, per group per forum, requiring ≥ 2 actors.
- With ≥ ~10 actors: block CV 3 × 25.
- A curve of the result against the number of seeds.
- Sensitivity analyses: seeds from court documents vs test labels from other sources; blocking by document
  (co-defendants).
- **Primary metric R@50:** the share of the held-out actor's personas in the top 50 of its fold, averaged over actors.
  With one held-out actor per fold, top-50 *precision* is bounded by (test personas)/50 and carries no information. The
  mean P@k over folds equals R@k/k, so methods are ordered identically.

## 7. Fold generator, reference rankings, runner

```
labels ─► src/darkties/evaluation/folds.py ─► folds/ ─► method (src/darkties/ranking/baselines.py or a team pipeline) ─► rankings/ ─► src/darkties/evaluation/runner.py ─► result
```

**Fold generator** (`src/darkties/evaluation/folds.py`).
- **Inputs:** the seed list, the group table, a match file `nick,persona,verdict` (result of the metadata review: credible
  / possible / excluded) and the forum population (nodes of the reply graph; labelled personas without an edge are added).
- **Rules:**
  - a block is a connected component of the persona–actor graph on one forum, so one person is one block and a shared
    nick merges persons;
  - a block belongs to a unit only if **all** its actors have a qualifying label in the group; otherwise it is
    ambiguous and excluded;
  - a unit needs ≥ 2 blocks;
  - optionally, units are keyed by ATT&CK id (`--unit attck`), because Conti and TrickBot are two group ids with
    the same persons;
  - role `excluded` marks labelled personas that are neither seed nor test in a fold (other group, "possible"
    match, ambiguous block). They are removed from the evaluated population and never counted as negatives.
- **Schemes:** loo, block, curve (seed-count curve), evidence (court documents → other sources), document (blocking by
  document), null (null label sets with the same block structure, for the full permutation test).
- **Safeguards:** validation before writing (no block both seed and test in a fold; every block tested exactly once in
  loo); deterministic for a given seed; a manifest with the SHA-256 of all inputs.

**Reference rankings** (`src/darkties/ranking/baselines.py`): random, degree, shortest path, common neighbours, PPR α = 0.5 / 0.85,
PPR/degree — the methods of E6 (part 1) and of the proposal's E4a. PPR is computed by power iteration on a sparse matrix
(6 ms per fold on AntiChat, 27,869 personas) and equals `networkx.pagerank` to 1e-9. The method receives **only the
seeds** of a fold.

**Runner** (`src/darkties/evaluation/runner.py`).
- **Per test persona in its fold:** R@k with ties as an expectation, AUC against the other eligible personas, and
  R at a fixed number of false positives (descriptive, for H3's "matched false-positive budgets").
- **Aggregation:** persona → actor → unit → overall, equal weights *[proposal]*.
- **Tests:**
  - *conditional*: held-out personas replaced by random eligible personas of the same fold, 10,000 times;
  - *full*: the null label sets go through the whole leave-one-out with the method recomputed — only for cheap
    methods, because an agent pipeline cannot be rerun 1,000 times;
  - worst-case noise on the evaluation side: the best ceil(f·B) blocks of each unit removed;
  - matched negatives with balance diagnostics;
  - paired sign-flip comparison of methods over blocks, with Holm;
  - strata: tier, seed centrality tertile, direct tie to a seed.
- A missing ranking file for any fold is an error, so a method cannot skip hard folds.

**How it was tested** (`tests/test_folds_runner.py`, `[tests_folds_runner]`, a few seconds). A synthetic forum with planted
cases of known outcome:
- a shared nick merging two actors;
- an ambiguous block across groups;
- "possible" and "excluded" matches;
- an actor with only an L2 label;
- a forum with a single actor that must be rejected;
- two group ids with one ATT&CK id.

Checks:
- PPR equals networkx; shortest path and common neighbours equal explicit enumeration;
- R@k equals P@k·k of `src/darkties/evaluation/metrics.py`, and AUC is identical, on a fold with one test persona;
- the Monte Carlo p of the paired comparison agrees with the exact p from all 2⁶ sign patterns;
- the "oracle" ranking gives R@k = 1;
- evaluation with rankings computed in memory equals evaluation from files (the E6 route = the E2b route);
- leak, missing file, a tampered ranking and a typo in the match file are rejected with exit code 2;
- a deliberately broken counting rule is detected.

## 8. E2b dry run on AZSecure `[e2b_units_group_id, e2b_units_attck, e2b_units_broad]`

**Input** `inputs/persona_matches.csv`: the outcome of the metadata review of part 1 §3 — 3 credible, 3 possible,
2 excluded (persons in custody when the posts were written). A DanaBot candidate found later is **deliberately not
listed**. Its match to the person named in the FBI complaint is our own inference, without confirmation in the data,
so we do not publish it as a hit (proposal §4.8, risk of harm). Even with it, DanaBot would have a single actor on
AntiChat.

**Result:** **0 evaluation units** in all three variants:
- default;
- units by ATT&CK id;
- widest: "possible" matches and L2 labels included.

Every group has at most one labelled actor per forum. E2b cannot run on AZSecure as labelled today. This is the
protocol-level form of part 1's finding that labels are the blocker.

## 9. E6 through the protocol `[e6p_*, e6p_summary, e6p_calibration, e6p_calibration_weak]`

**Question.** If Conti were on this forum, would the **E2b protocol** — knowing only the members that carry a label —
detect the held-out actor? Part 1 used fixed seeds and scored all 301 members. Here the route is exactly the E2b one,
and the other Conti members stay in the population as **unlabelled** personas, as they would in reality.

**Design** (`src/darkties/experiments/e6/protocol.py`).
- **Injection:** the functions of part 1 and §3 (mapping random / activity; q = 1.0 / 0.5 / 0.2; whole group or 30
  random members).
- **Labels:** the pseudonyms of the ATT&CK group G0102 (Conti + TrickBot) that are nodes of the Conti graph — 19
  nodes, **17 actors** (two persons have two nodes; "Bentley" merges two OFAC persons).
- **Pipeline:** fold generator (loo) → reference rankings computed in memory → runner (conditional test with 2,000
  permutations, noise f = 0.2).
- **Runs:** 100 repetitions × 24 settings; the output is deterministic (a rerun gives an identical file).

**Command** (one forum × one mapping):
```
uv run python -I -X utf8 -m darkties.experiments.e6.protocol <data>/azsecure/graphs/rutor_eve_b.csv rutor <data>/conti/conti_edges.csv <data>/seeds/seeds_v0.csv <data>/seeds/labels_groups.csv <data>/conti/e6p_rutor_random.csv 100 random q1.0,q0.5,q0.2 whole,rand30 2000 0
uv run python -I -X utf8 -m darkties.experiments.e6.protocol_summary <data>/conti/e6p_summary.txt <the four e6p_*.csv files>
```

**Results** (PPR α = 0.5; `e6p_summary.txt`, section "SUMMARY TABLE"; ranges over the two forums and two
mappings):

| Scenario | q | Unit exists | Labelled actors | Power R@50 | Power after noise f = 0.2 | R@50 (mean) |
|---|---|---|---|---|---|---|
| whole group | 1.0 | 100% | 17 | 100% | 100% | 0.49–0.55 |
| whole group | 0.5 | 100% | 17 | 100% | 100% | 0.44–0.56 |
| whole group | 0.2 | 100% | 17 | 99–100% | 32–98% | 0.27–0.45 |
| 30 members | 1.0 | 51–64% | 2.8–2.9 | 55–69% | 39–67% | 0.39–0.61 |
| 30 members | 0.5 | 58–66% | 2.6 | 36–40% | 22–33% | 0.24–0.26 |
| 30 members | 0.2 | 59–68% | 2.5–2.7 | 20–24% | 12–20% | 0.14 |

*Power = share of repetitions with p < 0.05 among repetitions where a unit exists.*

- **Whole group: the protocol detects Conti in every setting.** Under noise the weakest case is activity mapping at
  q = 0.2 on RuTor (32%).
- **30 members: often there is nothing to evaluate** (no unit in a third to a half of repetitions). Where there is,
  the test succeeds in 20–69% of cases. This is what E2b would look like on a real forum with a few labels.
- **PPR α = 0.5 was never significantly worse than shortest path** (0% of repetitions in every setting). It was
  better in 31–100% of whole-group repetitions. With 2–3 actors the paired comparison has too few blocks to separate
  the methods.
- **R@50 is depressed by unlabelled members.** With the whole group and q = 1, PPR has AUC ≈ 0.99 but R@50 ≈ 0.5,
  because the top 50 fill with Conti members who carry no label. This is a property of evaluation against known
  labels (positive–unlabelled), not an error of the method; such flags are what E7 adjudicates.
- **Why AUC is not the headline metric.** Degree alone reached a significant AUC in 1,200 of 1,200 whole-group
  repetitions (and 34% with 30 members), but a significant R@50 in only 32% (mean R@50 0.044). Injected ties raise the
  members' degree, and under the activity mapping group hubs are forum hubs. A significant AUC does not separate
  affiliation from activity. Hence R@50, plus the degree baseline and matched negatives in every report.

**Calibration of the conditional test against the full test** (PPR α = 0.5, RuTor, random mapping):
- **Strong signal** (whole group): both tests sit at their minimum p in all 40 repetitions — not informative.
- **Weak signal** (30 members, q = 1.0 / 0.5, 200 null sets): a unit existed in 47 of 80 repetitions. Decisions at
  α = 0.05 agreed in **47/47**, Spearman ρ of the p-values 0.99, and the share of significant results was identical
  (43% and 29%). The p-values are bimodal (R@50 = 0 gives p = 1), which explains part of the agreement.
- This supports using the conditional test for expensive pipelines. It is one forum and one method; to be repeated
  on the final data.

## 10. Reproducibility fixes

- **Expected checksums of derived results were silently lost.** `expected/derived.json` is regenerated by the export
  script, and checksums added by hand were overwritten. `verify` skipped missing keys without a warning. The export
  now computes all of them, and `verify` warns when a result file exists but has no expected checksum (tested by
  removing one key). After regeneration all checksums equal the ones recorded earlier, so the files did not change.
- **Unit tests are a step group** (`test`) of `src/darkties/reproduce.py`, run first; they need no data. `scikit-learn` was added to
  the dependencies (now the `dev` group of `pyproject.toml`), used only by the metric tests.
- **`--jobs N`** runs the independent simulation runs in parallel. Run one after another, a full reproduction would
  take an estimated 4–5 hours (sum of the single-run times; not measured end to end); with `--jobs 8` it took ~77 min.
  The results do not depend on the order, because every script seeds its own generator. Failures in parallel mode
  are reported with the step's log (tested on dummy scripts).
- **Full run from an empty data directory** (2026-11-29, `--jobs 8`): `verify` reported 0 failures and 0 warnings, and
  every checksum of raw files and results matched (`docs/reproduction.md` §8).
- **The AZSecure downloader** crashed when an archive was present without a manifest entry (read-only file,
  `PermissionError`). Found by the first from-scratch test of this version; it now replaces such a file.
- **Determinism:** the E6 protocol run and the default E6 path were rerun and produced byte-identical files.

## 11. Assumptions without a literature source (new in part 2)

- **Primary metric R@50 and equal weights** (persona → actor → unit). k = 50 is the middle value of the proposal.
- **Conditional permutation test for expensive pipelines** (calibrated in §9, one forum).
- **Block = actor** (the principle is from Picart-Armada et al.; the transfer to persons is ours); ambiguous blocks
  excluded.
- **Thresholds:**
  - ≥ 2 actors per unit (a logical minimum; analogy to Navlakha & Kingsford);
  - ≥ 10 actors for block CV;
  - 10 draws per point of the seed-count curve;
  - 5 matched negatives; matching on post count and tenure.
- **Noise f = 0.2 on both sides** (Huang et al. use 10/20%). "A conclusion survives" = the confirmatory test stays
  significant after Holm and no method comparison changes sign. With 2 actors this removes half of a unit.
- **Wrong-seed variants** random → random and central → hub (top 1%); the worst case taken as the lower of the two.
- **E6:**
  - activity mapping by degree quantiles (an extreme case);
  - role-dependent visibility with w = √(deg_u · deg_v);
  - the 30-member scenario;
  - visibility levels.
- **Evidence types** from the document column: court document = indictment or complaint.

## 12. Decisions needed from the team (updated)

1. **What counts as APT** (part 1 §8.1). New argument: OFAC links TrickBot members to Russian intelligence.
2. **PPR α = 0.5 as an E4a reference** — now supported under all robustness variants and seed noise. PPR/degree only as
   a sensitivity variant (not robust).
3. **Role of AZSecure.** Today it has no E2b unit; recommendation: test bed only.
4. **Protocol v0:**
   - primary metric (R@50);
   - split scheme (leave one actor out);
   - file formats for the agent and graph pipelines — a pipeline runs **once per fold**.
5. **E6 with chat content or structure only.** The proposal describes injected "communication traces … under altered
   surface features"; ours is structure only, because chat content is not sent to external models.
6. **What if CrimeBB also has no group with ≥ 2 labelled actors on one forum.** For example: a unit of "APT personas in
   general" (seeds from several groups), L2 labels, or moving the weight to E6 and E7. Each option changes a research
   question; to be decided with the supervisor.

## References (new in part 2)

- Huang, Li, Candan, Sapino — *"Can you really trust that seed?": Reducing the Impact of Seed Noise in Personalized
  PageRank*, ASONAM 2014.
- Jain, White, Radivojac — *Recovering True Classifier Performance in Positive-Unlabeled Learning*, AAAI 2017.
- Kloumann, Kleinberg — *Community membership identification from small seed sets*, KDD 2014 (abstract only).
- McSherry, Najork — *Computing Information Retrieval Performance Measures Efficiently in the Presence of Tied Scores*,
  ECIR 2008, LNCS 4956:414–421.
- Navlakha, Kingsford — *The power of protein interaction networks for associating genes with diseases*,
  Bioinformatics 26(8):1057–1063, 2010.
- Phipson, Smyth — *Permutation P-values Should Never Be Zero*, Stat. Appl. Genet. Mol. Biol. 9(1):39, 2010.
- Picart-Armada et al. — *Benchmarking network propagation methods for disease gene identification*, PLOS Comput. Biol.
  15(9):e1007276, 2019.
- Smucker, Allan, Carterette — *A Comparison of Statistical Significance Tests for Information Retrieval Evaluation*,
  CIKM 2007 (abstract only).
- Stuart — *Matching Methods for Causal Inference: A Review and a Look Forward*, Statistical Science 25(1):1–21, 2010.
- U.S. Department of the Treasury (OFAC) — press releases of 2023-02-09 and 2023-09-07 on TrickBot.
