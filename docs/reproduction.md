# Reproducing the feasibility tests (November–December 2026)

This guide re-creates, from public sources, the data and every number in
[`docs/feasibility_tests_2026-11.md`](feasibility_tests_2026-11.md) (part 1),
[`docs/feasibility_tests_2026-11_part2.md`](feasibility_tests_2026-11_part2.md) (part 2: evaluation tooling, E6
robustness, the evaluation protocol) and [`docs/feasibility_tests_2026-12.md`](feasibility_tests_2026-12.md) (part 3:
account linking, contact identifiers, quote graph, time windows, label lock). Section 7 explains how to evaluate your own pipeline with the same tools. The
repository contains **code, checksums and
a few hand-made input lists** (`inputs/`) — no forum posts and no leaked chats. You download the data yourself;
`scripts/reproduce.py` then checks that you got exactly the same files and results.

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

- Python 3.12 (tested: 3.12.7, Windows 10) and `pip install -r requirements.txt` (networkx, numpy, scipy;
  scikit-learn only for the unit tests; the rest is the standard library).
- About 2 GB of free disk space (a full run used 1.7 GB, of which the SQLite corpus is 1.4 GB), network access to `justice.gov` (API only),
  `web.archive.org`, `raw.githubusercontent.com` and `sanctionslistservice.ofac.treas.gov` (OFAC list).
- Run all commands from the repository root.

## 3. Hand-made inputs (`inputs/`)

Nine small files were prepared by hand during the work and are versioned in `inputs/`; the step `inputs` of
`reproduce.py` copies them into `data/seeds/` (an existing file there is never overwritten — a differing one stops the
run with a warning). **All nine are locked by checksum** (`scripts/expected/derived.json` → `labels_lock_sha256`,
protocol §3.5): `verify` fails if any of them differs, in `inputs/` or in the data directory, or if `inputs/` holds a
file that is not locked. Changing a label means re-locking in the same commit.

The labels are stored as three linked tables (since 2026-11-27; before that one flat list), so that aliases of the same
person, the forum where an alias is documented and the exact source page can be used by scripts. `build_seeds.py`
validates them (columns, allowed values, links between the tables, duplicates) and writes the flat seed list
`seeds_v0.csv` used by the analyses. No real names are stored — persons are identified by an `actor_id` and a pseudonym.

| File | Content | How it was made |
|---|---|---|
| `labels_groups.csv` | 20 groups: id, name, type (`financial` / `state` / `mixed`), category for the positive class (`apt` / `collaboration` = L2 / `outside` = not a positive; decision 7, protocol §3.1), MITRE ATT&CK id, notes | from the same sources as the aliases |
| `labels_actors.csv` | 71 actors (persons): id, role, document that links the aliases of one person | DOJ press releases, indictments, the FBI complaint in the DanaBot case, U.S. Treasury (OFAC) sanctions releases of 2023-02-09, 2023-09-07 and 2025-02-11 with the OFAC sanctions list (part 3 §11) |
| `labels_aliases.csv` | 125 aliases: alias, actor, group, affiliation level, tier, channel (forum), document, page, public date, notes | read by hand in the same documents; the Infraud and GozNym seeds are added automatically later by `build_seeds.py` (220 seeds in total) |
| `conti_roles_doj.txt` | the 4 personas whose roles are named in the DOJ TrickBot/Conti release of 2023-09-07 | from that release |
| `candidates_b0.txt` | 17 `NICK@forum` candidates selected for the metadata review (W1.1) | chosen by hand from the W1.1 string matches |
| `candidates_w12.txt` | 8 `NICK@forum` candidates reported in the graph statistics (W1.2) | subset of the above |
| `persona_matches.csv` | 17 rows `nick,persona,verdict,actor_id,notes`: outcome of the metadata reviews as input to the fold generator (7 `credible`, 8 `possible`, 2 `excluded`) | from the reviews in part 1 §3 and part 3 §2 and §11, including the DanaBot candidate of part 2 §8 |
| `l1_constraints.csv` | 2 custody periods `actor_id,from,to,source` (when an actor could not have posted) | DOJ press releases (part 3 §1) |
| `manual_contacts.csv` | 16 contact identifiers of DanaBot actors (ICQ, Jabber, e-mail) | read by hand in the DanaBot complaint, each checked on the page image (part 3 §4) |

The candidate lists and the match file are working artefacts (string matches and our ratings, not confirmed
identities), not attributions. The contact identifiers are copied from a public court document.

## 4. One command

```
python scripts/reproduce.py --data-dir data
```

This runs five step groups (`test`, `download`, `build`, `analyze`, `verify`) and stops at the first failing step. Times
were measured on the full run from an empty data directory of 2026-11-29 (section 8: `--jobs 8`, Windows 10, 12-core
CPU, data on an encrypted volume; AZSecure archives copied in beforehand, so their 271 MB download is not included).
Times of the simulation runs are per run, with up to 8 runs in parallel; a run alone is faster (E6 base runs alone:
~10 min / ~33 min, measured 2026-11-22):

| Group | Step | Script | Output in `data/` | Approx. time |
|---|---|---|---|---|
| test | unit tests of the metrics, folds and runner (synthetic data, no download) | `test_evaluate_ranking.py`, `test_folds.py` | — (prints `ALL OK`) | ~10 s + ~5 s |
| test | unit tests of the quote parser, L1 linking, contact search and time-window graphs (part 3) | `test_a7.py`, `test_l1.py`, `test_contacts.py`, `test_a64.py`, `test_graphs_window.py` | — | seconds each |
| download | DOJ press releases | `doj_sweep.py` | `doj_2026-11-17/` | ~2 min |
| download | AZSecure archives (Wayback) | `azsecure_download.py` | `azsecure/raw/`, `azsecure/MANIFEST.csv` (271 MB) | ~1 min when the archives are present (index queries only); the download itself not measured |
| download | Conti leak (paper repository, pinned commit) | `conti_download.py` | `conti/raw/` (44 MB) | ~5 s |
| download | DOJ indictments (Wayback) | `doj_indictments_download.py` | `doj_indictments/` | ~40 s |
| download | OFAC SDN list, legacy CSV (live; no archived copy exists) | `ofac_download.py` | `ofac/raw/`, `ofac/MANIFEST.csv` (7 MB) | seconds |
| build | SQLite corpus | `azsecure_to_sqlite.py` | `azsecure/azsecure.sqlite` | ~1 min |
| build | date normalisation | `azsecure_dates.py` | table `dates` | ~5 s |
| build | copy hand-made inputs (section 3) | (built in) | `seeds/` | < 1 s |
| build | seed list | `build_seeds.py` | `seeds/seeds_v0.csv` | < 1 s |
| build | Conti graph check and rebuild | `conti_structure.py` | `conti/conti_structure.txt`, `conti/conti_edges.csv` | ~1 s |
| build | Conti name list | `conti_nicks.py` | `conti/conti_nicks.csv` | ~1 s |
| analyze | W1.1 seed matching, metadata review of the candidates | `w11_match_seeds.py`, `w11_b0_metadata.py` | `azsecure/w11_*` | ~1 s |
| analyze | L1 account linking with handle rarity and custody filter (part 3 §1) | `l1_linking.py` | `azsecure/l1_candidates.csv`, `_summary.txt` | seconds |
| analyze | contact identifiers: profile fields, OFAC e-mails, search in posts (part 3 §4) | `azsecure_contacts.py`, `ofac_contacts.py`, `a64_search_contacts.py` | `azsecure/author_contacts.csv`, `ofac/ofac_cyber_contacts.csv`, `azsecure/a64_contacts.csv` | minutes (reads the raw dumps) |
| analyze | W1.2 structure profile, reply graphs | `w12_structure_profile.py`, `w12_graph.py` | `azsecure/w12_*`, `azsecure/graphs/` | ~10 s |
| analyze | A7 quote structure probe, quote graph (a) and union (ab), impact (part 3 §5) | `quotes_structure.py`, `a7_quotes.py`, `a7_impact.py` | `azsecure/a7_*`, `azsecure/graphs/*_eve_{a,ab}.csv` | minutes (reads the raw dumps) |
| analyze | time-window graph tool: regression against all full graphs (part 3 §7) | `test_graphs_window.py --data` | — | ~1 min |
| analyze | W1.3/W1.4 synthetic injection (4 runs) + summaries | `w13_injection.py`, `w13_summarize.py` | `azsecure/w13_*` | 20 s – 3.5 min per run |
| analyze | E6 Conti injection (RuTor, AntiChat) + summaries | `e6_conti_injection.py`, `e6_summarize.py` | `conti/e6_*` | ~12 min / ~43 min per run |
| analyze | E6 with the union graph (ab) as host (2 runs) + summaries + comparison with (b) (part 3 §5) | `e6_conti_injection.py`, `e6_summarize.py`, `e6_ab_comparison.py` | `conti/e6_{rutor,antichat}_ab*`, `conti/e6_ab_comparison.txt` | as the E6 base runs |
| analyze | E6 analysis (paired tests, mechanism, seed quality) | `e6_analysis.py` | `conti/e6_analysis.txt` | ~5 s |
| analyze | E6 robustness variants: activity mapping, role-dependent visibility (4 runs; part 2 §3) | `e6_conti_injection.py` (arguments 7–8) | `conti/e6_{rutor,antichat}_{activity,role}.csv` | ~12 min / ~44 min per run |
| analyze | robustness analysis (W1–W4) | `e6_robustness.py` | `conti/e6_robustness.txt` | seconds |
| analyze | E6 part 2: wrong seeds (4 runs; part 2 §4) | `e6_seed_noise.py` | `conti/e6_noise_{rutor,antichat}_{random,activity}.csv` | ~18 min / ~60 min per run |
| analyze | seed-noise analysis (S1–S4) | `e6_noise_analysis.py` | `conti/e6_noise_analysis.txt` | seconds |
| analyze | E6 through the evaluation protocol (4 runs) + summary (part 2 §9) | `e6_protocol.py`, `e6_protocol_summarize.py` | `conti/e6p_{rutor,antichat}_{random,activity}.csv` (+ `_comparisons.csv`), `conti/e6p_summary.txt` | ~8 min (RuTor) / ~28 min (AntiChat) per run |
| analyze | E2b dry run on AZSecure, 3 variants (part 2 §8) | `build_folds.py` | `folds_azsecure_{group_id,attck,broad}/manifest.json` | seconds |
| analyze | E2b units after L1 and the review, with group categories and the unit "class", 5 variants (part 3 §3) | `build_folds.py` | `folds_azsecure_a63_*/manifest.json` | seconds |
| analyze | calibration of the conditional vs the full permutation test (2 runs) | `e6_protocol.py` | `conti/e6p_calibration_rutor.csv`, `conti/e6p_calibration_weak_rutor.csv` | ~3 min / ~1 min |
| verify | checksums and key numbers | (built in) | — | seconds |

Note on times: without `--jobs` the steps run one after another (estimated 4–5 hours in total); with `--jobs 8` the
whole run took ~77 min (section 8).

Useful options: `--dry-run` (print commands only), `--steps download,build` (selected groups), `--only e6_rutor`
(one step; names are printed by `--dry-run`), `--jobs 8` (run the 20 independent simulation runs — W1.3, E6 base,
robustness, wrong seeds, E6 through the protocol, calibration — and the two unit tests in parallel; the output of each
run goes to `<data>/logs/<step>.log`; summaries run after all runs have finished). Every script seeds its own random
generator, so `--jobs` does not change any result. Every step can also be run by hand — the exact command is printed before
it runs and is documented at the top of each script.

## 5. What "verify" checks

- sha256 of every downloaded raw file against `scripts/expected/{azsecure,conti,doj_indictments}.csv` (hard check), and of
  the OFAC list against `scripts/expected/ofac.csv` (soft check: the list changes over time; ours is from 2026-12-06);
- **label lock:** the 9 hand-made inputs, in `inputs/` and in the data directory, against `labels_lock_sha256`; no
  unlocked file in `inputs/` (hard check);
- **graphs:** the 34 reply/quote graph files of AZSecure against `graphs_sha256`, and the quote table `a7_quotes.csv`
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

The expected values in `scripts/expected/` are generated by a script from the data we used, not typed by hand.

## 6. Known caveats

- **OFAC list:** downloaded live; the Wayback Machine holds only redirects for these addresses (checked 2026-12-09), so
  a later download can differ from ours (a warning, not a failure). The seed list does not depend on it — the
  TrickBot aliases from the OFAC releases are in `inputs/labels_aliases.csv`; only the e-mail table of part 3 §4 does.
- **DOJ API:** results change as new releases are published; the 2026-11-17 sweep had 2,542 releases. The `keyword`
  parameter is ignored by the API — the script filters with `parameters[title]`.
- **Internet Archive:** occasionally slow or rate-limited; the scripts retry. The indictments are fetched from fixed
  archive timestamps; the AZSecure downloader takes the newest archived copy of each file (CDX API) — `verify` compares
  it with the checksums of the copies we used (timestamps listed in `scripts/expected/azsecure.csv`).
- **AZSecure licence** (archived portal page): free for non-commercial research. Some dumps contain only the first page
  of each thread (threads stop at 20 posts) — see the report, section 4.
- **Conti data** comes from the repository of Manatova et al. (2026) at commit `73222516`; it contains chat contents in
  Russian. Only `.json`, `.txt` and the published `.graphml` are downloaded.

## 7. Evaluating your own pipeline with the same tools

The protocol (`docs/evaluation_protocol.md` §4–§6) evaluates every method on the same folds. A pipeline (agents, graph
layers, a baseline) only has to produce one ranking file per fold.

1. **Generate the folds** once, from the frozen labels (never after seeing results):
   ```
   python -I -X utf8 scripts/build_folds.py --labels data/seeds/seeds_v0.csv --groups data/seeds/labels_groups.csv --matches data/seeds/persona_matches.csv --population-graph <forum>=<reply graph csv> --out data/folds [--unit attck] [--schemes loo,block,curve,evidence,document,null]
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
   python -I -X utf8 scripts/baseline_rankings.py --folds data/folds --graph <forum>=<reply graph csv> --out data/rankings [--methods ppr0.5,degree]
   ```
3. **Evaluate** all methods at once (paired comparisons between them are included):
   ```
   python -I -X utf8 scripts/evaluate_folds.py --folds data/folds --rankings data/rankings --out result.json --graph <forum>=<reply graph csv> [--features features.csv] [--null-method ppr0.5] [--per-block per_actor.csv]
   ```
   - The output JSON contains aggregates only.
   - `--per-block` writes values per actor id; keep that file local.
   - A missing ranking file for any fold is an error.
   - `--features` (`persona,<numbers>`, e.g. post count and tenure) enables the matched-negative comparison.
   - `--null-method` runs the full permutation test for a built-in cheap method (needs the scheme `null` in step 1).

A single ranking can also be scored directly with `scripts/evaluate_ranking.py --labels … --ranking … --out …` (see its
header).

## 8. Full run from an empty data directory

Latest test: 2026-12-12, with the labels of part 3 §11, from an empty data directory with `--jobs 8` (AZSecure
archives copied in, as below):

- **Wall time ~97 min** (log created 21:53, last written 23:30).
- **Result:** `verify: 0 failure(s), 1 warning(s)` — the warning is again the live OFAC list (1 of 3 files equal to
  our 2026-12-06 copy); all other checks pass, including all 22 simulation result tables, the L1 candidates and the
  contact matches byte for byte, and the E2b units (0, 0, 0, 0, 0, 1, 1, 3).

Earlier test on 2026-12-09 with the version of part 3, from an empty data directory:

```
python scripts/reproduce.py --data-dir <empty directory> --jobs 8
```

- **Wall time ~100 min** (log file created 16:55, last written 18:35). The longest single runs: E6 wrong seeds on
  AntiChat (random and activity mapping, ~63 min each) and E6 on the AntiChat reply + quote graph (~58 min).
- **Result:** `verify: 0 failure(s), 1 warning(s)`:
  - the warning is expected: the OFAC list downloaded on the day of the test matched our 2026-12-06 copy in 1 of 3
    files (the list changes over time). The cyber-related contacts extracted from it were still identical byte for
    byte, and so were the A6.4 contact matches;
  - the 9 locked label tables match their checksums, both in `inputs/` and in the data directory, and `inputs/` holds
    no unlocked table;
  - all 34 reply / quote graphs (variants b, a, ab) are identical byte for byte, and the time-window tool rebuilds
    them unchanged;
  - the L1 candidate list and the A7 quote table are identical byte for byte;
  - the E2b dry run gives 0 units in the three earlier variants and 0, 0, 1, 1, 3 units in the five A6.3 variants
    (group / group broad / class / class broad / class with category C). The A6.3 steps were added after the run had
    started; they were run afterwards on the same data directory with `--only`, followed by `--steps verify`.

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
