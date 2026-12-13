# Reproducing the feasibility tests (November–December 2026)

This guide re-creates, from public sources, the data and every number in
[`docs/feasibility_tests_2026-11.md`](feasibility_tests_2026-11.md) (part 1),
[`docs/feasibility_tests_2026-11_part2.md`](feasibility_tests_2026-11_part2.md) (part 2: evaluation tooling, E6
robustness, the evaluation protocol) and [`docs/feasibility_tests_2026-12.md`](feasibility_tests_2026-12.md) (part 3:
account linking, contact identifiers, quote graph, time windows, label lock). Section 7 explains how to evaluate your own pipeline with the same tools. The
repository contains **code, checksums and
a few hand-made input lists** (`inputs/`) — no forum posts and no leaked chats. You download the data yourself;
`src/darkties/reproduce.py` then checks that you got exactly the same files and results.

## 1. Before you start — handling the data

The data includes underground-forum posts, leaked criminal chats (with victims' information) and indictments with
names. Please follow the team's rules:

- Keep the data directory **outside version control**. `data/` is git-ignored; never `git add -f` it.
- Prefer an **encrypted container** (we use a VeraCrypt file container mounted as a drive, with `data/` pointing into
  it). Unmount it when not working.
- Downloaded archives and documents are made read-only by the download scripts. **Never execute anything from the data** and do not open the
  dumps in tools that run macros or scripts. The scripts run Python in isolated mode (`-I`) so that a downloaded
  file cannot shadow a Python module; pickle files are never downloaded.
- Be careful with the **content of forum posts and chats** — it can contain disturbing or illegal material. Do not
  commit it, and do not send it to external LLM APIs (pending the supervisor's decision on data-use terms).
  Pseudonyms, candidate lists and other derived tables are fine.

## 2. Requirements

- Python 3.12 (tested: 3.12.7, Windows 10) and [uv](https://docs.astral.sh/uv/). `uv sync` creates `.venv/` with the
  package `darkties` and the exact versions from `uv.lock` (networkx, numpy, scipy; scikit-learn only for the unit
  tests; the rest is the standard library). Commands below are run with `uv run`, which uses that environment.
- About 2 GB of free disk space (a full run used 1.7 GB, of which the SQLite corpus is 1.4 GB), network access to `justice.gov` (API only),
  `web.archive.org`, `raw.githubusercontent.com` and `sanctionslistservice.ofac.treas.gov` (OFAC list).
- Run all commands from the repository root.

## 3. Hand-made inputs (`inputs/`)

Nine small files were prepared by hand during the work and are versioned in `inputs/`; the step `inputs` of
`src/darkties/reproduce.py` copies them into `data/seeds/` (an existing file there is never overwritten — a differing one stops the
run with a warning). **All nine are locked by checksum** (`expected/derived.json` → `labels_lock_sha256`,
protocol §3.5): `verify` fails if any of them differs, in `inputs/` or in the data directory, or if `inputs/` holds a
file that is not locked. Changing a label means re-locking in the same commit: `uv run darkties expected --labels-only`
writes the new checksums (see `CONTRIBUTING.md`).

The labels are stored as three linked tables (since 2026-11-27; before that one flat list), so that aliases of the same
person, the forum where an alias is documented and the exact source page can be used by scripts. `src/darkties/labels/seeds.py`
validates them (columns, allowed values, links between the tables, duplicates) and writes the flat seed list
`seeds_v0.csv` used by the analyses. No real names are stored — persons are identified by an `actor_id` and a pseudonym.

| File | Content | How it was made |
|---|---|---|
| `labels_groups.csv` | 20 groups: id, name, type (`financial` / `state` / `mixed`), category for the positive class (`apt` / `collaboration` = L2 / `outside` = not a positive; decision 7, protocol §3.1), MITRE ATT&CK id, notes | from the same sources as the aliases |
| `labels_actors.csv` | 71 actors (persons): id, role, document that links the aliases of one person | DOJ press releases, indictments, the FBI complaint in the DanaBot case, U.S. Treasury (OFAC) sanctions releases of 2023-02-09, 2023-09-07 and 2025-02-11 with the OFAC sanctions list (part 3 §11) |
| `labels_aliases.csv` | 125 aliases: alias, actor, group, affiliation level, tier, channel (forum), document, page, public date, notes | read by hand in the same documents; the Infraud and GozNym seeds are added automatically later by `src/darkties/labels/seeds.py` (220 seeds in total) |
| `conti_roles_doj.txt` | the 4 personas whose roles are named in the DOJ TrickBot/Conti release of 2023-09-07 | from that release |
| `candidates_metadata_review.txt` | 17 `NICK@forum` candidates selected for the metadata review (part 1 §3) | chosen by hand from the string matches of `src/darkties/labels/seed_matching.py` |
| `candidates_reply_graph.txt` | 8 `NICK@forum` candidates reported in the reply-graph statistics (part 1 §4) | subset of the above |
| `persona_matches.csv` | 17 rows `nick,persona,verdict,actor_id,notes`: outcome of the metadata reviews as input to the fold generator (7 `credible`, 8 `possible`, 2 `excluded`) | from the reviews in part 1 §3 and part 3 §2 and §11, including the DanaBot candidate of part 2 §8 |
| `l1_constraints.csv` | 2 custody periods `actor_id,from,to,source` (when an actor could not have posted) | DOJ press releases (part 3 §1) |
| `manual_contacts.csv` | 16 contact identifiers of DanaBot actors (ICQ, Jabber, e-mail) | read by hand in the DanaBot complaint, each checked on the page image (part 3 §4) |

The candidate lists and the match file are working artefacts (string matches and our ratings, not confirmed
identities), not attributions. The contact identifiers are copied from a public court document.

## 4. One command

```
uv sync
uv run python -I -X utf8 -m darkties.reproduce --data-dir data
```
(equivalently `uv run darkties reproduce --data-dir data`). The experimental parameters of the steps (host forums,
repetitions, visibility scenarios, robustness variants, E2b label settings) are read from `configs/reproduce.toml`;
the checksums and numbers in `expected/` belong to that file as published, so a changed value is a different
experiment and `verify` reports the differences (`--config <file>` runs with another file). Each step below can also be run on its own through the
`darkties` command, which runs the same module with the same interpreter flags: `uv run darkties --help` lists the
groups (`acquire`, `corpus`, `labels`, `graphs`, `rank`, `evaluate`, `experiments`), `uv run darkties <group> --help`
their commands, and `uv run darkties <group> <command> --help` the arguments of the module.

The unit tests alone (synthetic data, no download, about 15 s): `uv run pytest`. The regression test on the real
data runs only with `--azsecure-dir data/azsecure`; without it it is reported as skipped. Continuous integration
(`.github/workflows/ci.yml`) runs the lint, the formatting check and these unit tests on Linux and Windows for every
pull request and every push to `main`; `just check` runs the same commands locally.

The reproduction command runs five step groups (`test`, `download`, `build`, `analyze`, `verify`) and stops at the first failing step. Times
were measured on the full run from an empty data directory of 2026-11-29 (section 8: `--jobs 8`, Windows 10, 12-core
CPU, data on an encrypted volume; AZSecure archives copied in beforehand, so their 271 MB download is not included).
Times of the simulation runs are per run, with up to 8 runs in parallel; a run alone is faster (E6 base runs alone:
~10 min / ~33 min, measured 2026-11-22):

| Group | Step | Script | Output in `data/` | Approx. time |
|---|---|---|---|---|
| test | unit tests of the shared helpers (Holm, checksums, download retries without network) and of the ranking-method interface and registry; smoke tests of the `darkties` command (every command has a module, every module imports without side effects); the step parameters in `configs/reproduce.toml` match the published results; the writer of `expected/derived.json` writes every key that `verify` checks | `tests/test_common.py`, `tests/test_ranking.py`, `tests/test_cli.py`, `tests/test_reproduce_config.py`, `tests/test_expected.py` | — (pytest summary) | ~1 s each |
| test | unit tests of the metrics, folds and runner (synthetic data, no download) | `tests/test_metrics.py`, `tests/test_folds_runner.py` | — (pytest summary) | ~10 s + ~5 s |
| test | unit tests of the quote parser, L1 linking, contact search, time-window graphs, DOJ pool building (without network), forum names in documents and OFAC pseudonyms (part 3) | `tests/test_quote_graph.py`, `tests/test_account_linking.py`, `tests/test_profile_contacts.py`, `tests/test_contact_search.py`, `tests/test_time_windows.py`, `tests/test_doj_press_releases.py`, `tests/test_forum_mentions.py`, `tests/test_ofac_pseudonyms.py` | — | seconds each |
| download | DOJ press releases (15 title words) | `src/darkties/acquisition/doj_press_releases.py` | `doj_2026-11-17/` | ~2 min |
| download | DOJ press releases, 32 further title words (part 3 §11) | `src/darkties/acquisition/doj_press_releases_extended.py` | `doj_extended/doj_raw.json` (59 MB) | not measured; ~280 result pages with 1.5 s pauses |
| download | AZSecure archives (Wayback) | `src/darkties/acquisition/azsecure.py` | `azsecure/raw/`, `azsecure/MANIFEST.csv` (271 MB) | ~1 min when the archives are present (index queries only); the download itself not measured |
| download | Conti leak (paper repository, pinned commit) | `src/darkties/acquisition/conti.py` | `conti/raw/` (44 MB) | ~5 s |
| download | DOJ indictments (Wayback) | `src/darkties/acquisition/doj_indictments.py` | `doj_indictments/` | ~40 s |
| download | OFAC SDN list, legacy CSV (live; no archived copy exists) | `src/darkties/acquisition/ofac.py` | `ofac/raw/`, `ofac/MANIFEST.csv` (7 MB) | seconds |
| build | SQLite corpus | `src/darkties/corpus/azsecure_sqlite.py` | `azsecure/azsecure.sqlite` | ~1 min |
| build | date normalisation | `src/darkties/corpus/dates.py` | table `dates` | ~5 s |
| build | copy hand-made inputs (section 3) | (built in) | `seeds/` | < 1 s |
| build | seed list | `src/darkties/labels/seeds.py` | `seeds/seeds_v0.csv` | < 1 s |
| build | Conti graph check and rebuild | `src/darkties/graphs/conti_graph.py` | `conti/conti_structure.txt`, `conti/conti_edges.csv` | ~1 s |
| build | Conti name list | `src/darkties/labels/conti_nicks.py` | `conti/conti_nicks.csv` | ~1 s |
| analyze | seed matching, metadata profile of the candidates for the review (part 1 §3) | `src/darkties/labels/seed_matching.py`, `src/darkties/labels/candidate_metadata.py` | `azsecure/seed_matches.csv`, `azsecure/candidate_metadata.txt` | ~1 s |
| analyze | L1 account linking with handle rarity and custody filter (part 3 §1) | `src/darkties/labels/account_linking.py` | `azsecure/l1_candidates.csv`, `_summary.txt` | seconds |
| analyze | contact identifiers: profile fields, OFAC e-mails, search in posts (part 3 §4) | `src/darkties/labels/profile_contacts.py`, `src/darkties/labels/ofac_contacts.py`, `src/darkties/labels/contact_search.py` | `azsecure/author_contacts.csv`, `ofac/ofac_cyber_contacts.csv`, `azsecure/contact_matches.csv` | minutes (reads the raw dumps) |
| analyze | OFAC pseudonyms not yet among the seeds, and their L1 candidates in AZSecure (part 3 §11) | `src/darkties/labels/ofac_pseudonyms.py`, `src/darkties/labels/account_linking.py` | `ofac/ofac_new_pseudonyms.csv`, `azsecure/l1_candidates_ofac.csv`, `_summary.txt` | seconds |
| analyze | names of the AZSecure forums in the full text of both DOJ pools (part 3 §11) | `src/darkties/labels/forum_mentions.py` | `doj_extended/forum_mentions.json`, `doj_extended/forum_mentions.txt` | seconds |
| analyze | thread-structure profile, reply graphs (b) (part 1 §4) | `src/darkties/graphs/thread_profile.py`, `src/darkties/graphs/reply_graph.py` | `azsecure/thread_profile.txt`, `azsecure/reply_graph_report.txt`, `azsecure/graphs/*_eve_b.csv` | ~10 s |
| analyze | quote structure probe, quote graph (a) and union (ab), impact (part 3 §5) | `src/darkties/graphs/quote_structure.py`, `src/darkties/graphs/quote_graph.py`, `src/darkties/experiments/quote_impact.py` | `azsecure/quote_structure.txt`, `azsecure/quotes.csv`, `azsecure/quote_graph_report.txt`, `azsecure/quote_impact.txt`, `azsecure/graphs/*_eve_{a,ab}.csv` | minutes (reads the raw dumps) |
| analyze | time-window graph tool: regression against all full graphs (part 3 §7) | `tests/test_time_windows.py --azsecure-dir` | — | ~1 min |
| analyze | semi-synthetic injection of a regular group (4 runs) + summaries (part 1 §5) | `src/darkties/experiments/synthetic_injection.py`, `src/darkties/experiments/synthetic_injection_summary.py` | `azsecure/synthetic_injection_*` | 20 s – 3.5 min per run |
| analyze | E6 Conti injection (RuTor, AntiChat) + summaries | `src/darkties/experiments/e6/injection.py`, `src/darkties/experiments/e6/summary.py` | `conti/e6_*` | ~12 min / ~43 min per run |
| analyze | E6 with the union graph (ab) as host (2 runs) + summaries + comparison with (b) (part 3 §5) | `src/darkties/experiments/e6/injection.py`, `src/darkties/experiments/e6/summary.py`, `src/darkties/experiments/e6/quote_host_comparison.py` | `conti/e6_{rutor,antichat}_ab*`, `conti/e6_ab_comparison.txt` | as the E6 base runs |
| analyze | E6 analysis (paired tests, mechanism, seed quality) | `src/darkties/experiments/e6/analysis.py` | `conti/e6_analysis.txt` | ~5 s |
| analyze | E6 robustness variants: activity mapping, role-dependent visibility (4 runs; part 2 §3) | `src/darkties/experiments/e6/injection.py` (arguments 7–8) | `conti/e6_{rutor,antichat}_{activity,role}.csv` | ~12 min / ~44 min per run |
| analyze | robustness analysis (W1–W4) | `src/darkties/experiments/e6/robustness.py` | `conti/e6_robustness.txt` | seconds |
| analyze | E6 part 2: wrong seeds (4 runs; part 2 §4) | `src/darkties/experiments/e6/seed_noise.py` | `conti/e6_noise_{rutor,antichat}_{random,activity}.csv` | ~18 min / ~60 min per run |
| analyze | seed-noise analysis (S1–S4) | `src/darkties/experiments/e6/seed_noise_analysis.py` | `conti/e6_noise_analysis.txt` | seconds |
| analyze | E6 through the evaluation protocol (4 runs) + summary (part 2 §9) | `src/darkties/experiments/e6/protocol.py`, `src/darkties/experiments/e6/protocol_summary.py` | `conti/e6p_{rutor,antichat}_{random,activity}.csv` (+ `_comparisons.csv`), `conti/e6p_summary.txt` | ~8 min (RuTor) / ~28 min (AntiChat) per run |
| analyze | E2b dry run on AZSecure, 3 variants (part 2 §8) | `src/darkties/evaluation/folds.py` | `folds_azsecure_{group_id,attck,broad}/manifest.json` | seconds |
| analyze | E2b units after L1 and the review, with group categories and the unit "class", 5 variants (part 3 §3) | `src/darkties/evaluation/folds.py` | `folds_azsecure_all_forums_*/manifest.json` | seconds |
| analyze | calibration of the conditional vs the full permutation test (2 runs) | `src/darkties/experiments/e6/protocol.py` | `conti/e6p_calibration_rutor.csv`, `conti/e6p_calibration_weak_rutor.csv` | ~3 min / ~1 min |
| verify | checksums and key numbers | (built in) | — | seconds |

Note on times: without `--jobs` the steps run one after another (estimated 4–5 hours in total); with `--jobs 8` the
whole run took ~77 min (section 8).

Useful options: `--dry-run` (print commands only), `--steps download,build` (selected groups), `--only e6_rutor`
(one step; names are printed by `--dry-run`), `--jobs 8` (run the 20 independent simulation runs — synthetic injection, E6 base,
robustness, wrong seeds, E6 through the protocol, calibration — and the two unit tests in parallel; the output of each
run goes to `<data>/logs/<step>.log`; summaries run after all runs have finished). Every script seeds its own random
generator, so `--jobs` does not change any result. Every step can also be run by hand — the exact command is printed before
it runs and is documented at the top of each script.

## 5. What "verify" checks

- sha256 of every downloaded raw file against `expected/{azsecure,conti,doj_indictments}.csv` (hard check), and of
  the OFAC list against `expected/ofac.csv` (soft check: the list changes over time; ours is from 2026-12-06);
- **label lock:** the 9 hand-made inputs, in `inputs/` and in the data directory, against `labels_lock_sha256`; no
  unlocked file in `inputs/` (hard check);
- **graphs:** the 34 reply/quote graph files of AZSecure against `graphs_sha256`, and the quote table `quotes.csv`
  (hard check);
- the corpus: 671,585 posts in 12 forums (hard check);
- the Conti graph: all rebuild stages equal to the paper (2,426 → 1,490 → 1,456 conversations, 301 members, 19,039
  conversation units) and the published graph equal to the paper's Table 1 except the diameter (hard check);
- the Conti edge list checksum (hard check);
- checksums of the seed list and of all E6 result tables — base runs, robustness variants, seed noise, E6 through the
  protocol, calibration (soft check — they can legitimately differ: the DOJ API returns new releases over time, and
  floating-point results may change with other library versions); a result file that exists but has no expected
  checksum is reported (a silently skipped check is not a check);
- checksums of the L1 candidates, the OFAC e-mail table, the contact hits and the E6 runs on the union graph (soft
  check, for the same reasons);
- the number of E2b evaluation units on AZSecure: three variants of the part-2 dry run (expected 0) and five variants
  of part 3 (expected 0, 0, 1, 1, 3) (soft check).

The expected values in `expected/` are generated by a script from the data we used, not typed by hand.

## 6. Known caveats

- **OFAC list:** downloaded live; the Wayback Machine holds only redirects for these addresses (checked 2026-12-09), so
  a later download can differ from ours (a warning, not a failure). The seed list does not depend on it — the
  TrickBot aliases from the OFAC releases are in `inputs/labels_aliases.csv`; only the e-mail table of part 3 §4 does.
- **DOJ API:** results change as new releases are published; the 2026-11-17 sweep had 2,542 releases, the extended
  pool of 2026-12-10 10,796 (12,363 unique together). The API filters by title only (`parameters[title]`; keyword,
  topic, component and body parameters are ignored) and returns at most 50 results per page. A later run can
  therefore find more releases naming a forum than part 3 §11 reports; the forum-name search is not checked by
  `verify`.
- **Internet Archive:** occasionally slow or rate-limited; the scripts retry. The indictments are fetched from fixed
  archive timestamps; the AZSecure downloader takes the newest archived copy of each file (CDX API) — `verify` compares
  it with the checksums of the copies we used (timestamps listed in `expected/azsecure.csv`).
- **AZSecure licence** (archived portal page): free for non-commercial research. Some dumps contain only the first page
  of each thread (threads stop at 20 posts) — see the report, section 4.
- **Conti data** comes from the repository of Manatova et al. (2026) at commit `73222516`; it contains chat contents in
  Russian. Only `.json`, `.txt` and the published `.graphml` are downloaded.

## 7. Evaluating your own pipeline with the same tools

The protocol (`docs/evaluation_protocol.md` §4–§6) evaluates every method on the same folds. A pipeline (agents, graph
layers, a baseline) only has to produce one ranking file per fold.

1. **Generate the folds** once, from the frozen labels (never after seeing results):
   ```
   uv run python -I -X utf8 -m darkties.evaluation.folds --labels data/seeds/seeds_v0.csv --groups data/seeds/labels_groups.csv --matches data/seeds/persona_matches.csv --population-graph <forum>=<reply graph csv> --out data/folds [--unit attck] [--schemes loo,block,curve,evidence,document,null]
   ```
   `data/folds/manifest.json` lists the units and the rejected units with the reason. Each unit has:
   - `folds.csv` with columns `fold_id, scheme, persona, role, block, seed_blocks`;
   - `population.csv`;
   - `blocks.csv`.

   Personas are `forum:nick`.
2. **Run your method once per fold.** Read **only** the rows with `role = seed` of that fold, and write
   `rankings/<method>/<unit>/<fold_id>.csv` with columns `persona,score` (higher = more likely affiliated). Personas
   without a score may be omitted; they are placed last. Do not read the test rows or the label tables. The reference
   methods do exactly this:
   ```
   uv run python -I -X utf8 -m darkties.ranking.baselines --folds data/folds --graph <forum>=<reply graph csv> --out data/rankings [--methods ppr0.5,degree]
   ```
   A method written in Python on the same graph can subclass `RankingMethod` from `src/darkties/ranking/base.py`
   (one method: `score(graph, seeds, rng_seed)` → a score per graph node) and be added with `register()`; it is then
   called by name through `rank()` like the reference methods (`src/darkties/ranking/baselines.py` shows seven; a
   complete example that writes the ranking files is in [`src/darkties/ranking/README.md`](../src/darkties/ranking/README.md)).
3. **Evaluate** all methods at once (paired comparisons between them are included):
   ```
   uv run python -I -X utf8 -m darkties.evaluation.runner --folds data/folds --rankings data/rankings --out result.json --graph <forum>=<reply graph csv> [--features features.csv] [--null-method ppr0.5] [--per-block per_actor.csv]
   ```
   - The output JSON contains aggregates only.
   - `--per-block` writes values per actor id; keep that file local.
   - A missing ranking file for any fold is an error.
   - `--features` (`persona,<numbers>`, e.g. post count and tenure) enables the matched-negative comparison.
   - `--null-method` runs the full permutation test for a built-in cheap method (needs the scheme `null` in step 1).

A single ranking can also be scored directly with
`uv run python -I -X utf8 -m darkties.evaluation.metrics --labels … --ranking … --out …` (see the header of
`src/darkties/evaluation/metrics.py`).

## 8. Full run from an empty data directory

Latest test: 2026-12-12, with the labels of part 3 §11, from an empty data directory with `--jobs 8` (AZSecure
archives copied in, as below):

- **Wall time ~97 min** (log created 21:53, last written 23:30).
- **Result:** `verify: 0 failure(s), 1 warning(s)` — the warning is again the live OFAC list (1 of 3 files equal to
  our 2026-12-06 copy); all other checks pass, including all 22 simulation result tables, the L1 candidates and the
  contact matches byte for byte, and the E2b units (0, 0, 0, 0, 0, 1, 1, 3).

Earlier test on 2026-12-09 with the version of part 3, from an empty data directory:

```
uv run python -I -X utf8 -m darkties.reproduce --data-dir <empty directory> --jobs 8
```

- **Wall time ~100 min** (log file created 16:55, last written 18:35). The longest single runs: E6 wrong seeds on
  AntiChat (random and activity mapping, ~63 min each) and E6 on the AntiChat reply + quote graph (~58 min).
- **Result:** `verify: 0 failure(s), 1 warning(s)`:
  - the warning is expected: the OFAC list downloaded on the day of the test matched our 2026-12-06 copy in 1 of 3
    files (the list changes over time). The cyber-related contacts extracted from it were still identical byte for
    byte, and so were the contact matches in the posts;
  - the 9 locked label tables match their checksums, both in `inputs/` and in the data directory, and `inputs/` holds
    no unlocked table;
  - all 34 reply / quote graphs (variants b, a, ab) are identical byte for byte, and the time-window tool rebuilds
    them unchanged;
  - the L1 candidate list and the quote table are identical byte for byte;
  - the E2b dry run gives 0 units in the three earlier variants and 0, 0, 1, 1, 3 units in the five variants over all
    forums (group / group broad / class / class broad / class with category C, part 3 §3). These five steps were added
    after the run had started; they were run afterwards on the same data directory with `--only`, followed by
    `--steps verify`.

The previous full test (2026-11-29, part 2) took ~77 min with the result below.

- **Result (2026-11-29):** `verify: 0 failure(s), 0 warning(s)`:
  - all raw files match their checksums (AZSecure 20/20, Conti 6/6, indictments 11/11);
  - the corpus has 671,585 posts in 12 forums;
  - the Conti graph is rebuilt equal to the paper;
  - the seed list, the Conti edge list and all 16 E6 result tables (base runs, robustness variants, wrong seeds, E6
    through the protocol, calibration) are identical byte for byte;
  - there are 0 E2b units in all three variants of the dry run.
- **AZSecure archives:** to spare the Internet Archive, the archives and their `MANIFEST.csv` were copied in from our
  earlier download. The downloader then only queries the archive index and skips the files; `verify` checks them
  against the expected checksums as usual.
- **Part 1 alone** was tested the same way on 2026-11-22 (run sequentially, identical results).
