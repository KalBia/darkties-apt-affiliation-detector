# DarkTies — Evaluation protocol (v0.1 draft, 2026-12-09; v0 2026-11-28)

**Changes in v0.1 (2026-12-09):** decision 7 (APT definition, §3.1) and decision 1 (PPR as reference method, §8) are
closed; sanctioned service providers not tied to a labelled group are not positives (§3.1); alias → persona matching
now starts from the L1 linking module (§3.3); the label lock is implemented — every hand-made input has a SHA-256 that
the `verify` step of `src/darkties/reproduce/` enforces (§3.5, §12); the interaction graphs of AZSecure (reply, quote and union) have checksums
(§12); a time-window graph tool exists for E3/E5 (§2). Still open before v1: §14.

**Status:** v0.1 = framework for team review; **not frozen**. Covers E1 (labels), E2b (affiliation ranking, H1) and E6
(robustness), plus the parts shared with E3, E4a, E4b and E5 (ranking format, metrics, tests). Owner of this draft:
data & labels / E2b / E6 (Igor). Items marked **[DECISION]** need a team decision before v1; items marked
**[proposal]** are our choices without a direct source and are open to change. Everything else cites a source or a
feasibility result (`docs/feasibility_tests_2026-11.md`).

**Why a written protocol.** DP 4.1: *"The evaluation protocol is written down and frozen before the final runs, so that
no design choice can be tuned to the answers it produces."* DP 4.9 lists circularity as a threat to validity and
pre-registration as its mitigation. With 3–10 known positives per forum, every free choice below (metric, k, seed/test
split, PPR variant, noise fraction, forum) can move the result, so all of them are fixed here first.

**Two stages.**
- **v0 (now):** everything that can be fixed without the target data — metrics, tests, splits, strata, robustness,
  file formats.
- **v1 (before final runs):** the concrete corpus and forums, the label tables with checksums, the number of positives
  per unit, code commit, RNG seeds. v1 is frozen by merging it to `main` and tagging the commit `protocol-v1` **before
  anyone sees a final-run result**. After that, changes are allowed only as entries in the deviation log (§13).

---

## 1. Hypothesis and primary outcome

- **H1 (discrimination), DP §3:** affiliated personas (gold and silver tiers) *"receive higher affiliation scores than
  matched non-affiliated personas and appear at the top of the ranking more often than a random reshuffling of the
  labels would predict"*.
- **Primary outcome, DP Table 1:** top-k precision and the PR curve. DP 4.2.2: k = 10, 50, 200; nDCG against seed
  actors; permutation tests that shuffle the labels.

**Refinement — decided 2026-12-10: R@50 is the single primary metric** (the alternative, Holm over R@10/50/200,
was not chosen). Under the seed/test split of §4 (leave one actor out), each fold has one held-out
actor, so top-k *precision* in the DP sense (fraction of the first k that are positives) is bounded by
(test personas)/k and is not informative. We propose:

| Quantity | Definition | Role |
|---|---|---|
| **R@50** (held-out recall in top-50) | per held-out actor: expected share of its test personas ranked in the top 50 of its fold ranking (ties: expectation over orderings); unit value = mean over actors. Recall over the held-out members is the evaluation used for seed-based PPR by Kloumann, Ugander & Kleinberg (PNAS 2017) | **primary, confirmatory** (decided 2026-12-10) |
| R@10, R@200 | as above | secondary |
| AUC of held-out personas | per fold, against all non-labelled candidates | secondary (uses all positions — more power with few positives) |
| AP, nDCG | as computed by `src/darkties/evaluation/metrics.py` | secondary |
| P@10/50/200 in the DP sense | only in units with block CV (≥ ~10 actors, §4) and in the deployment ranking judged in E7 | secondary / E7 |
| Matched-negative score | share of matched non-affiliated personas scored below the held-out persona (§6) | **co-primary for the "matched" clause of H1** [proposal] |

Rationale for a single primary metric: DP Table 1 names a family (top-k precision, PR curve). Testing all of it
confirmatorily requires a multiplicity correction over correlated metrics; one pre-specified metric does not. k = 50 is
the middle DP value [proposal]. Alternative: Holm over R@10/50/200 as three confirmatory tests.

Relation to P@k: in a fold with one held-out persona, P@k = hit/k, so the mean P@k over folds equals R@k/k. Methods
are ordered identically; R@k is reported because it is on a 0–1 scale.

Why not AUC as primary (feasibility E6 through this protocol, 2026-11-28): with the Conti structure injected into a
forum graph, **degree alone** reached a significant AUC in 100% of repetitions (1200/1200), but a significant R@50
in only 32% (mean R@50 0.044). A significant AUC therefore does not separate affiliation from activity. AUC stays
secondary, and every table reports the degree baseline (§7) and the matched-negative comparison (§6). R@50 is in
turn depressed by unlabelled members of the same group ranked at the top: in the same setting PPR has AUC ≈ 0.99 but
R@50 ≈ 0.5 (positive–unlabelled evaluation; flagged personas without labels are judged in E7).

**"Subsequently corroborated" (DP 4.2.2).** In E2b the positives are labels that already exist (held out from the
seeds), not later corroboration. Genuinely later corroboration is measured by E3 (labels published after the cutoff)
and E7 (analyst adjudication of flagged personas without labels). The protocol states this explicitly. Because
unlabelled personas are treated as negatives although some may be affiliated, AUC and PR values against known labels
are **underestimates** (Jain, White & Radivojac, AAAI 2017); correcting them needs the unknown positive rate, so we
report uncorrected values as conservative.

## 2. Data

| Item | v0 rule | Status |
|---|---|---|
| Corpus | CrimeBB and/or AZSecure (DP 4.1) | **[DECISION 3]** role of AZSecure: main corpus or test bed only; CrimeBB pending |
| Evaluation unit | one APT group on one forum (`forum × group_id`) | fixed |
| Unit eligibility | ≥ 2 actors of the group with a credible persona on the forum (§3) | fixed — follows Navlakha & Kingsford 2010, who discard diseases with a single known gene because they cannot be validated |
| Interaction graph | reply graph of the method of DP[18] (Pastrana et al.), as in feasibility part 1 §4 | fixed; graph-construction variants belong to the graph owner (E3/E4b) and must be fixed in v1. Available (2026-12): (b) reply in a thread started by W (`src/darkties/graphs/reply_graph.py`), (a) explicit quote of W's post (`src/darkties/graphs/quote_graph.py`), (ab) their sum; any of them restricted to a time window (`src/darkties/graphs/time_windows.py`; an edge is dated by the replying/quoting post, the thread starter is taken from the whole history) |
| Candidate population | all personas of the forum in the evaluation window; personas without a score are placed last as one tie (`--population`), so a method that scores only part of the graph gains nothing from omissions | fixed |
| Activity threshold | none by default; any threshold must be fixed in v1 | [proposal] |
| Evaluation window | whole archive for E2b; time split is E3 | fixed |

## 3. Labels (E1)

**Model.** Three tables in `inputs/` (validated by `src/darkties/labels/seeds.py`):
- `labels_groups.csv`: `group_id, name, type, category, attck, notes` (`category`: §3.1);
- `labels_actors.csv`: `actor_id, description, link_source` (no real names);
- `labels_aliases.csv`: `alias, actor_id, group_id, level, tier, channel, document, page, public_date, notes`.

**Rules.**
1. **What counts as a positive — decided (decision 7, 2026-11-30): broad definition.** An APT is an organised,
   well-resourced, persistent adversary regardless of its sponsor (NIST SP 800-39, as used by Chen et al., CMS 2014),
   so state, mixed and financially motivated groups are all in scope. This matches DP 1.2, which names the Conti leak
   (a for-profit ransomware group) as a gold source of membership. Each group in `labels_groups.csv` has a
   `category`:
   - `apt` — the group itself runs organised, long-term campaigns (e.g. APT27, Conti/TrickBot, LockBit, DanaBot):
     in the positive class, with the level of its label;
   - `collaboration` (borderline) — suppliers of tools or infrastructure (a botnet operator, the seller
     of a ransomware builder used by a state group) and organised but untargeted banking-trojan groups (GozNym,
     SpyEye): in the positive class as **L2** (DP 1.1);
   - `outside` — carding communities, forums and markets, where "membership" means being a user: **not**
     positives; kept in the tables for an optional control set.

   **One confirmatory test over the whole positive class**; the composition by group type is reported descriptively
   only (today almost every forum-linked label belongs to a financially motivated group — a stated limitation).
   **Service providers on sanction lists that are not tied to a labelled group** (e.g. a sanctioned VPN service whose
   account appears on a forum) are not positives (2026-12-09). Membership claims come from official attribution
   (gold); ATT&CK/MISP serve as vocabulary and silver.
2. **Tiers and levels** (DP 1.2, 1.1): gold and silver are persona labels; bronze is never a persona label. Membership
   (L3) claims only from gold. Every result is reported with its tier (§7).
3. **Alias → forum persona.** An alias becomes a persona label only after (a) a candidate match on the forum and
   (b) a metadata review without post content (registration date, activity period, forum section). Candidates come
   from the L1 linking module `src/darkties/labels/account_linking.py`: exact and normalised handles (as in feasibility part 1 §3),
   homoglyphs, transliteration, leetspeak, stripped digits, edit distance 1, and decoded profile slugs on forums that
   store the author as a URL slug; each pair carries the rarity of the handle (Perito et al., PETS 2011) and a
   time-impossibility filter (custody periods from the documents). The module orders the review queue; it does not
   decide. Review outcomes go to `inputs/persona_matches.csv`. The outcomes are
   *credible*, *possible* or *excluded*, as in the metadata review of feasibility part 1 §3. Only credible matches
   are used as seeds or positives; credible + possible is a sensitivity analysis. Reason: one wrong seed among k ≤ 5
   is already ≥ 20% seed noise (feasibility part 2 §4).
4. **Shared handles.** One handle can be attributed to several actors (e.g. "Bentley" in two OFAC notices). Rule: the
   blocking unit is a connected component of the actor–alias graph, so actors sharing a handle form one block (§4). A
   block spanning different groups is excluded from seeds and positives.
5. **Label lock.** Every hand-made input in `inputs/` (the three label tables, the review outcomes, the custody
   periods, the contact identifiers and the candidate lists) has its SHA-256 in `expected/derived.json`
   (`labels_lock_sha256`); the `verify` step of `src/darkties/reproduce/` fails if a file in `inputs/` or in the data directory differs or if
   `inputs/` holds an unlocked file. Changing a label therefore means re-locking in the same commit
   (`uv run darkties expected --labels-only`), with the reason in
   the commit message — and, after v1, an entry in the deviation log (§13). At v1 the lock values go into §12. Labels
   added after the freeze are used only in E3/E7, never in E2b final runs.

## 4. Seed / test split

**Problem.** Seeds are inputs to the method; positives used for evaluation must not be seeds. With 3–10 positives per
unit, a fixed split leaves almost nothing to test.

**Literature.**
- Leave-one-out over known disease genes with ~4.6 genes per disease, using random-walk propagation from seeds
  (Navlakha & Kingsford, Bioinformatics 2010).
- When positives form densely connected clusters (protein complexes), ordinary cross-validation puts members of one
  cluster on both sides of the split and inflates propagation methods. In their benchmark, top-20 hits dropped from
  ~12 to < 4.5 under the corrected scheme. The remedies are "block" CV (a whole cluster in one fold) and
  "representative" CV (one member per cluster, the rest left out); they use 3 folds × 25 repetitions. Seeds from a
  different evidence type than the test labels gave much lower results (Picart-Armada et al., PLOS Comput. Biol.
  2019).
- Results depend on the number of seeds and their degrees (Kloumann & Kleinberg, KDD 2014, abstract); single seed,
  recall on the remaining block (Kloumann, Ugander & Kleinberg, PNAS 2017).

**Our cluster = one actor** (all personas/aliases of one person; block = component from §3.4). Hiding one alias while
another alias of the same person is a seed measures identity linkage (L1), not membership (L3).

**Scheme.**
1. **Main: leave one actor out** (block-wise), per unit. Each fold: test = all personas of one block; seeds = personas
   of all other blocks of the group. Every block is tested once.
2. **Units with ≥ ~10 blocks:** block CV, 3 folds × 25 repetitions (Picart-Armada et al.), so that the seed count is
   closer to real use. Reported next to (1), with P@k in the DP sense.
3. **Seed-count curve:** for each fold, random seed subsets of size 1 … m−1 (10 draws each [proposal]). Positives not
   used as seeds or test are removed from the population (as in "representative" CV).
4. **Sensitivity:**
   - (a) **cross-evidence:** seeds = gold from court documents, test = labels from other sources (leak, OFAC). Expected
     to be lower;
   - (b) **blocking by document:** co-defendants of one indictment as one block.
5. **Per fold:** seeds are removed from the population; positives of other groups are removed from the population
   (they are neither positives nor negatives for this unit — as `--stratum` of `src/darkties/evaluation/metrics.py` does).
6. **E3 (temporal split, graph owner) is a separate scheme;** E2b = block split, E3 = time split. E5 (cross-forum)
   uses the same unit definition.

## 5. Interface for pipelines (all experiments)

Rules below; step-by-step commands: [`pipeline_guide.md`](pipeline_guide.md).

- **Ranking file:** CSV `persona,score`; higher = more likely affiliated. The persona id is identical to the label
  tables (`<forum>:<handle>`), with no duplicates and finite scores. One file = one method × one fold.
- **Python methods on the forum graph** may instead implement `RankingMethod` (`src/darkties/ranking/base.py`) and be
  registered by name; they get the same input (graph and the fold's seeds only) and produce the same file.
- **Fold files** (generated from the frozen labels by `src/darkties/evaluation/folds.py`):
  - `folds/manifest.json`: parameters, SHA-256 of inputs and of the generator, included units, rejected units with
    the reason (e.g. fewer than 2 blocks; ambiguous blocks);
  - `folds/<unit>/folds.csv`: `fold_id, scheme, persona, role, block, seed_blocks`, with `role` ∈ `seed` | `test`
    | `excluded`. `excluded` is a labelled persona that is neither seed nor test in this fold (other group, match
    rated "possible", ambiguous block, block unused in the seed-count curve): it is removed from the evaluated
    population and is never a negative;
  - `folds/<unit>/folds_null.csv`: null label sets for the full-procedure permutation test (§6);
  - `folds/<unit>/population.csv`, `folds/<unit>/blocks.csv` (block → personas, actor ids, tier, evidence type).
  - Input: label table (`seeds_v0.csv`), group table, and a match file `nick,persona,verdict[,actor_id]` with the
    result of the metadata review (`credible` / `possible` / `excluded`).
  - The generator validates before writing (no block is both seed and test in a fold; in leave-one-out every block is
    the test exactly once) and is deterministic for a given seed.
- **Pipeline output:** `rankings/<method>/<unit>/<fold_id>.csv`. A pipeline receives only the seed personas of a fold
  and must not read `folds.csv` test rows or the label tables. Reference methods (random, degree, shortest path,
  common neighbours, PPR α = 0.5 / 0.85, PPR/degree): `src/darkties/ranking/baselines.py`. A pipeline runs **once per
  fold**, not once per forum.
- **Evaluation:** `src/darkties/evaluation/runner.py` reads all folds and rankings, computes per-fold values with the
  tie handling of `src/darkties/evaluation/metrics.py`, and aggregates and tests per §1, §6, §7 and §9. A missing ranking file
  for any evaluated fold is an error, so a method cannot silently skip hard folds. Tests:
  `tests/test_folds_runner.py` (synthetic world with known answers, including deliberately broken inputs).
- Output JSON contains aggregates only (no persona names). Per-actor ranks are kept locally for analysis; the paper
  reports them anonymised (DP 4.8).

## 6. Metrics and statistical tests

**Metrics** (`src/darkties/evaluation/metrics.py`, tested against brute force and scikit-learn 1.6.1):
- P@k, AP, nDCG (full and @k), AUC. Ties = average over all orderings consistent with the scores (McSherry & Najork,
  ECIR 2008). Ties are real here: PPR = 0 outside the seed component, unscored personas last.
- **Matched negatives** (H1 "matched non-affiliated personas"):
  - greedy 1:5 matching without replacement on log1p of (post count, tenure in days), Mahalanobis distance with the
    covariance of the negative pool (Stuart, Statistical Science 2010);
  - balance is reported (|SMD| < 0.25, variance ratio 0.5–2; Rubin 2001 via Stuart). A unit whose matching fails
    balance is not used for the matched clause;
  - 5 negatives per positive and the feature set are [proposal].

**Aggregation** [proposal]: within a unit, actors weigh equally (mean over blocks), so that an actor with many aliases
does not dominate. Across units, each unit weighs equally. Per-unit and per-actor results are always reported.

**Confirmatory test of H1.** One test of the pooled primary statistic (R@50, mean over units). One-sided, α = 0.05.
p = (b+1)/(m+1) (Phipson & Smyth 2010).
- **Null by label permutation over the whole procedure** (DP: *"repeatedly shuffle the labels"*): random label sets
  with the same block structure (same number of blocks and personas per block) are drawn from the unlabelled
  population of each unit. Each set goes through the entire leave-one-actor-out procedure; m = 1000 [proposal]. This
  is required because folds are not independent — the seeds of one fold are the test of another.
- **Expensive pipelines** (agents) cannot be rerun 1000×. For them [proposal]: a conditional test — under H0 the
  held-out personas' positions in each fold ranking are exchangeable with those of non-seed unlabelled personas, so
  positions are permuted within each fold ranking (what `src/darkties/evaluation/metrics.py` does, 10 000 permutations). The
  conditional test is calibrated against the full-procedure test on the cheap baselines (PPR, degree): both p-values
  are reported, and a large discrepancy is a deviation to report. First calibration (feasibility, RuTor, PPR
  α = 0.5, 30 Conti members on the forum): decisions at α = 0.05 agreed in 47/47 repetitions, Spearman ρ of the
  p-values 0.99 — one forum, one method; to be repeated on the final data.
- **Matched clause:** permutation within matched sets (which member is the positive), 10 000 permutations, pooled over
  folds.
- **Family:** {R@50 confirmatory, matched-negative confirmatory} → Holm over these two [proposal]. Per-unit tests,
  strata and secondary metrics are exploratory (Holm reported within each table, no confirmatory claim).

**Uncertainty.** Cluster bootstrap over blocks within units, 95% percentile interval, only for units with ≥ 8 blocks
[proposal]. With fewer blocks, all per-actor results are listed instead of an interval.

**Paired method comparisons** (E4a, agents owner; also E6). Paired sign-flip permutation on per-block differences of
the same statistic, two-sided, Holm within the pre-specified family, as in `src/darkties/experiments/e6/analysis.py`. For comparisons
over many queries, the randomization test ≈ bootstrap ≈ t-test, while Wilcoxon and sign tests are discouraged (Smucker,
Allan & Carterette, CIKM 2007, abstract). **Gap:** H3 asks for comparison *"at matched false-positive budgets"*; P@k
is a fixed list length, not a fixed false-positive budget. Recall at a fixed number of false positives is still to be
defined with the agents owner (§14).

## 7. Mandatory strata and reporting

Every E2b/E3/E4/E5 result table reports:
1. **Tier** (gold / silver), label level (L2 / L3) and the composition by group type — descriptive only (§3.1).
2. **Seed centrality:** degree percentile of the seeds in the forum graph, in tertiles. In feasibility E6, results
   depended mainly on seed centrality (Spearman ρ 0.45–0.80), so an unstratified mean partly measures seed quality.
3. **Number of seeds** (and the seed-count curve, §4.3).
4. **Reachability:** share of held-out personas with no path to any seed, and share with no direct tie to another
   group member. In E6, 40% of members lost all visible ties at the same mean tie count, roughly halving precision.
5. **Reference methods always present:** random and degree. Injected or poorly connected structures can look
   detectable through degree alone (feasibility lesson).
6. Counts: positives, positives without a score, personas outside the population, excluded blocks.

## 8. Reference methods in E2b

Random; degree; shortest path and common neighbours to seeds (DP 4.4.1 (i)); **PPR, α = 0.5 — decided (decision 1,
2026-11-30)**: PPR from a small seed set is the standard reference in seed-set expansion (Kloumann & Kleinberg, KDD
2014; Kloumann, Ugander & Kleinberg, PNAS 2017), so H3 is tested against it, not only against the weakest formula.
Evidence from feasibility E6: PPR α = 0.5 was never worse than shortest path in the base setting (0/96 paired
comparisons), worse in 2/192 robustness comparisons, and worse in 14/240 under seed noise. PPR normalised by degree is
reported only as a sensitivity variant, because it was not robust: it lost to shortest path in 40/96 comparisons when
group hubs were also forum hubs. In E2b these are context; the formal comparison with the pipeline is E4a (H3).

## 9. Robustness (E6) — always reported separately, never as the headline (DP 4.6)

**Part 1 — semi-synthetic injection.** Implemented today as **structure only**: the tie graph of Conti, rebuilt from
the leaked logs as in Manatova et al. 2026, embedded among real forum personas, with no chat content. Settings for the
final run (frozen methods, final forum):
- member → persona mapping: random, and activity-matched (group hubs → forum hubs). Report the range over both,
  because the mapping changes conclusions;
- tie visibility q ∈ {1.0, 0.5, 0.2}, uniform and role-dependent (central members' ties more / less visible at the
  same mean);
- seeds: the members named in the indictment, plus random seed sets of the same size.

**E6 through this protocol** (`src/darkties/experiments/e6/protocol.py`, 2026-11-28): the injected Conti structure is evaluated with
the same fold generator and runner as E2b — leave-one-actor-out on the 17 labelled Conti actors (19 graph nodes with
a G0102 label), the other members remain unlabelled personas. 100 repetitions × 24 settings (2 forums × 2 mappings
× 3 visibilities × whole group / 30 members). With the whole group on the forum the protocol detects it in 99–100% of
repetitions in every setting. With 30 members, a unit exists in only 51–68% of repetitions (2.5–2.9 labelled actors),
and power drops to 20–69%. PPR α = 0.5 was never significantly worse than shortest path. Summary:
`<data>/conti/e6p_summary.txt`.

**[DECISION]** DP describes injection of *"communication traces (adapted from leaked group chats) … under altered
surface features"*, i.e. content. A content version requires chat text processed only by a local model (no content to
external APIs) and a definition of "altered surface features". Options: build it, or describe E6 part 1 as
structural, with a justification.

**Part 2 — label-noise sensitivity** (DP 4.1, 4.6: *"every conclusion must survive a worst-case analysis in which a
fixed fraction of the labels is assumed to be incorrect"*). f = 0.2 (Huang et al., ASONAM 2014, use 10% and 20% seed
noise), plus 0.1 and 0.4 as sensitivity.
- **Evaluation side:** drop the ceil(f·A) held-out blocks with the best results. Removing the highest-ranked positives
  is the exact worst case for P@k, AP, AUC and binary nDCG under tie-averaged metrics (brute-force verified in
  `tests/test_metrics.py`). Under leave-one-out this is applied at unit level, not per fold (one block per fold).
- **Seed side:** replace ceil(f·k) seeds per fold, (a) random seeds → random unlabelled personas, and (b) most central
  seeds → forum hubs (top 1% by degree); take the minimum of (a) and (b). For k ≤ 4 the effective fraction r/k is
  ≥ 25% and is reported.
- **Survival rule** [proposal]: a conclusion survives if the confirmatory test stays significant (after Holm) under
  f = 0.2 on both sides, and the sign of every confirmatory method comparison is unchanged. Otherwise it is reported as
  "not robust to label noise".

## 10. Relation to other experiments

| Experiment | Owner (team division of work) | Uses from this protocol |
|---|---|---|
| E2a component validation | unassigned | — (own ground truth) |
| E3 temporal holdout (H2) | graph owner | ranking/fold format (§5), metrics (§6), strata (§7); own time split |
| E4a baselines (H3) | agents owner | format, metrics, paired tests (§6), reference methods (§8); FP-budget metric to define |
| E4b ablations (H4) | graph owner | format, paired tests |
| E5 cross-forum (H5) | unassigned | unit definition, metrics |
| E7 adjudication | unassigned | deployment ranking (all labels as seeds), top-k sample |

## 11. Confirmatory vs exploratory

- **Confirmatory (v1 lists them exactly):** H1 — R@50 pooled test and matched-negative test, gold + silver, main
  scheme (§4.1), full pipeline.
- **Exploratory:** everything else — strata, secondary metrics, block CV, seed-count curve, cross-evidence and
  document blocking, E6, per-unit tests.

## 12. Freeze record (filled at v1)

| Item | Value |
|---|---|
| Code commit / tag | `protocol-v1` → (hash) |
| `labels_groups.csv`, `labels_actors.csv`, `labels_aliases.csv` SHA-256 | current lock (all 9 inputs): `expected/derived.json` → `labels_lock_sha256`; the git history of that file records every re-lock. Final values copied here at v1 |
| Forum graphs SHA-256 | AZSecure, 12 forums, variants b / a / ab (2026-12-09): `derived.json` → `graphs_sha256`; CrimeBB at v1 if used |
| Units included (and excluded, with reason) | |
| RNG seeds | evaluation 2026; others listed per script |
| Parameters | k, m, f, matching features, c, PPR α |
| Reproduction | `uv run python -I -X utf8 -m darkties.reproduce` from an empty data directory |

## 13. Deviation log

| Date | Section | Change | Reason | Seen any final result before? |
|---|---|---|---|---|
| | | | | |

## 14. Open items before v1

1. ~~[DECISION 7] APT definition~~ — closed 2026-11-30 (§3.1); ~~[DECISION 1] PPR α = 0.5 as reference~~ — closed
   2026-11-30 (§8); **[DECISION 3] role of AZSecure** — still open (0 eligible units, item 6).
2. ~~Primary metric~~ — closed 2026-12-10: R@50 (§1); aggregation weights (§6) still open.
3. Seed/test scheme (§4) — agreement of all three owners; E3 boundary.
4. Content version of E6 part 1 (§9).
5. FP-budget metric for H3 (with the agents owner).
6. ~~Fold runner + fold generator~~ — done 2026-11-28 (`src/darkties/evaluation/folds.py`, `src/darkties/ranking/baselines.py`,
   `src/darkties/evaluation/runner.py`, `tests/test_folds_runner.py`). Dry run on AZSecure: **0 eligible units** (every group has at most one
   credible actor per forum, also with "possible" matches and L2 labels) — E2b cannot run on AZSecure as labelled
   today.
7. Owners of E1, E2a, E5, E7.

## References

- Chen, Desmet, Huygens — *A Study on Advanced Persistent Threats*, CMS 2014.
- Huang, Li, Candan, Sapino — *"Can you really trust that seed?": Reducing the Impact of Seed Noise in Personalized
  PageRank*, ASONAM 2014.
- Jain, White, Radivojac — *Recovering True Classifier Performance in Positive-Unlabeled Learning*, AAAI 2017.
- Kloumann, Kleinberg — *Community membership identification from small seed sets*, KDD 2014 (abstract only).
- Kloumann, Ugander, Kleinberg — *Block models and personalized PageRank*, PNAS 114(1):33–38, 2017.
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
- NIST SP 800-39 — definition of "advanced persistent threat" (CSRC glossary).
- DP[18] and Manatova et al. 2026: see `docs/literature_review.md` and `docs/feasibility_tests_2026-11.md`.
