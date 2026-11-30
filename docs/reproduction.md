# Reproducing the feasibility tests (November 2026)

This guide re-creates, from public sources, the data and every number in
[`docs/feasibility_tests_2026-11.md`](feasibility_tests_2026-11.md) (part 1) and
[`docs/feasibility_tests_2026-11_part2.md`](feasibility_tests_2026-11_part2.md) (part 2: evaluation tooling, E6
robustness, the evaluation protocol). Section 7 explains how to evaluate your own pipeline with the same tools. The
repository contains **code, checksums and
a few hand-made input lists** (`inputs/`) — no forum posts and no leaked chats. You download the data yourself;
`scripts/reproduce.py` then checks that you got exactly the same files and results.

## 1. Before you start — handling the data

The data includes underground-forum posts, leaked criminal chats (with victims' information) and indictments with
names. Please follow the team's rules:

- Keep the data directory **outside version control**. `dane/` and `data/` are git-ignored; never `git add -f` them.
- Prefer an **encrypted container** (we use a VeraCrypt file container mounted as a drive, with `dane/` pointing into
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
  `web.archive.org` and `raw.githubusercontent.com`.
- Run all commands from the repository root.

## 3. Hand-made inputs (`inputs/`)

Seven small files were prepared by hand during the work and are versioned in `inputs/`; the step `inputs` of
`reproduce.py` copies them into `dane/ziarna/` (an existing file there is never overwritten — a differing one stops the
run with a warning).

The labels are stored as three linked tables (since 2026-11-27; before that one flat list), so that aliases of the same
person, the forum where an alias is documented and the exact source page can be used by scripts. `ziarna_buduj.py`
validates them (columns, allowed values, links between the tables, duplicates) and writes the flat seed list
`ziarna_v0.csv` used by the analyses. No real names are stored — persons are identified by an `aktor_id` and a pseudonym.

| File | Content | How it was made |
|---|---|---|
| `etykiety_grupy.csv` | 19 groups: id, name, type (`finansowa` / `panstwowa` / `mieszana`), MITRE ATT&CK id, notes | from the same sources as the aliases |
| `etykiety_aktorzy.csv` | 69 actors (persons): id, role, document that links the aliases of one person | DOJ press releases, indictments, the FBI complaint in the DanaBot case, U.S. Treasury (OFAC) sanctions releases of 2023-02-09 and 2023-09-07 |
| `etykiety_aliasy.csv` | 119 aliases: alias, actor, group, affiliation level, tier, channel (forum), document, page, public date, notes | read by hand in the same documents; the Infraud and GozNym seeds are added automatically later by `ziarna_buduj.py` (214 seeds in total) |
| `conti_role_doj.txt` | the 4 personas whose roles are named in the DOJ TrickBot/Conti release of 2023-09-07 | from that release |
| `kandydaci_b0.txt` | 17 `NICK@forum` candidates selected for the metadata review (W1.1) | chosen by hand from the W1.1 string matches |
| `kandydaci_w12.txt` | 8 `NICK@forum` candidates reported in the graph statistics (W1.2) | subset of the above |
| `dopasowania_person.csv` | 8 rows `nick,persona,ocena,aktor_id,uwagi`: outcome of the metadata review as input to the fold generator (3 `wiarygodne` = credible, 3 `mozliwe` = possible, 2 `wykluczone` = excluded) | from the review in part 1 §3; a later DanaBot candidate is deliberately not listed (unconfirmed, see part 2 §8) |

The candidate lists and the match file are working artefacts (string matches and our ratings, not confirmed
identities), not attributions.

## 4. One command

```
python scripts/reproduce.py --data-dir dane
```

This runs five step groups (`test`, `download`, `build`, `analyze`, `verify`) and stops at the first failing step. Times
were measured on the full run from an empty data directory of 2026-11-29 (section 8: `--jobs 8`, Windows 10, 12-core
CPU, data on an encrypted volume; AZSecure archives copied in beforehand, so their 271 MB download is not included).
Times of the simulation runs are per run, with up to 8 runs in parallel; a run alone is faster (E6 base runs alone:
~10 min / ~33 min, measured 2026-11-22):

| Group | Step | Script | Output in `dane/` | Approx. time |
|---|---|---|---|---|
| test | unit tests of the metrics, folds and runner (synthetic data, no download) | `test_ocena_rankingu.py`, `test_podzialy.py` | — (prints `WSZYSTKO OK` = all OK) | ~10 s + ~5 s |
| download | DOJ press releases | `doj_sweep.py` | `doj_2026-11-17/` | ~2 min |
| download | AZSecure archives (Wayback) | `azsecure_pobierz.py` | `azsecure/surowe/`, `azsecure/MANIFEST.csv` (271 MB) | ~1 min when the archives are present (index queries only); the download itself not measured |
| download | Conti leak (paper repository, pinned commit) | `conti_pobierz.py` | `conti/surowe/` (44 MB) | ~5 s |
| download | DOJ indictments (Wayback) | `doj_akty_pobierz.py` | `doj_akty/` | ~40 s |
| build | SQLite corpus | `azsecure_do_sqlite.py` | `azsecure/azsecure.sqlite` | ~1 min |
| build | date normalisation | `azsecure_daty.py` | table `daty` | ~5 s |
| build | copy hand-made inputs (section 3) | (built in) | `ziarna/` | < 1 s |
| build | seed list | `ziarna_buduj.py` | `ziarna/ziarna_v0.csv` | < 1 s |
| build | Conti graph check and rebuild | `conti_struktura.py` | `conti/conti_struktura.txt`, `conti/conti_krawedzie.csv` | ~1 s |
| build | Conti name list | `conti_nicki.py` | `conti/conti_nicki.csv` | ~1 s |
| analyze | W1.1 seed matching, metadata review of the candidates | `w11_dopasuj_ziarna.py`, `w11_b0_metadane.py` | `azsecure/w11_*` | ~1 s |
| analyze | W1.2 structure profile, reply graphs | `w12_profil_struktury.py`, `w12_graf.py` | `azsecure/w12_*`, `azsecure/grafy/` | ~10 s |
| analyze | W1.3/W1.4 synthetic injection (4 runs) + summaries | `w13_wstrzykiwanie.py`, `w13_podsumuj.py` | `azsecure/w13_*` | 20 s – 3.5 min per run |
| analyze | E6 Conti injection (RuTor, AntiChat) + summaries | `e6_conti_wstrzykniecie.py`, `e6_podsumuj.py` | `conti/e6_*` | ~12 min / ~43 min per run |
| analyze | E6 analysis (paired tests, mechanism, seed quality) | `e6_analiza.py` | `conti/e6_analiza.txt` | ~5 s |
| analyze | E6 robustness variants: activity mapping, role-dependent visibility (4 runs; part 2 §3) | `e6_conti_wstrzykniecie.py` (arguments 7–8) | `conti/e6_{rutor,antichat}_{aktywnosc,rola}.csv` | ~12 min / ~44 min per run |
| analyze | robustness analysis (W1–W4) | `e6_odpornosc.py` | `conti/e6_odpornosc.txt` | seconds |
| analyze | E6 part 2: wrong seeds (4 runs; part 2 §4) | `e6_szum_ziaren.py` | `conti/e6_szum_{rutor,antichat}_{los,aktywnosc}.csv` | ~18 min / ~60 min per run |
| analyze | seed-noise analysis (S1–S4) | `e6_szum_analiza.py` | `conti/e6_szum_analiza.txt` | seconds |
| analyze | E6 through the evaluation protocol (4 runs) + summary (part 2 §9) | `e6_protokol.py`, `e6_protokol_podsumuj.py` | `conti/e6p_{rutor,antichat}_{los,aktywnosc}.csv` (+ `_porownania.csv`), `conti/e6p_podsumowanie.txt` | ~8 min (RuTor) / ~28 min (AntiChat) per run |
| analyze | E2b dry run on AZSecure, 3 variants (part 2 §8) | `podzialy_buduj.py` | `podzialy_azsecure_{grupa_id,attck,szeroko}/manifest.json` | seconds |
| analyze | calibration of the conditional vs the full permutation test (2 runs) | `e6_protokol.py` | `conti/e6p_kalibracja_rutor.csv`, `conti/e6p_kalibracja_slaba_rutor.csv` | ~3 min / ~1 min |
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

- sha256 of every downloaded raw file against `scripts/expected/{azsecure,conti,doj_akty}.csv` (hard check);
- the corpus: 671,585 posts in 12 forums (hard check);
- the Conti graph: all rebuild stages equal to the paper (2,426 → 1,490 → 1,456 conversations, 301 members, 19,039
  conversation units) and the published graph equal to the paper's Table 1 except the diameter (hard check);
- the Conti edge list checksum (hard check);
- checksums of the seed list and of all E6 result tables — base runs, robustness variants, seed noise, E6 through the
  protocol, calibration (soft check — they can legitimately differ: the DOJ API returns new releases over time, and
  floating-point results may change with other library versions); a result file that exists but has no expected
  checksum is reported (a silently skipped check is not a check);
- the number of E2b evaluation units on AZSecure in the three variants of the dry run (expected 0; soft check).

The expected values in `scripts/expected/` are generated by a script from the data we used, not typed by hand.

## 6. Known caveats

- **DOJ API:** results change as new releases are published; the 2026-11-17 sweep had 2,542 releases. The `keyword`
  parameter is ignored by the API — the script filters with `parameters[title]`.
- **Internet Archive:** occasionally slow or rate-limited; the scripts retry. The indictments are fetched from fixed
  archive timestamps; the AZSecure downloader takes the newest archived copy of each file (CDX API) — `verify` compares
  it with the checksums of the copies we used (timestamps listed in `scripts/expected/azsecure.csv`).
- **AZSecure licence** (archived portal page): free for non-commercial research. Some dumps contain only the first page
  of each thread (threads stop at 20 posts) — see the report, section 4.
- **Conti data** comes from the repository of Manatova et al. (2026) at commit `73222516`; it contains chat contents in
  Russian. Only `.json`, `.txt` and the published `.graphml` are downloaded.
- Script comments and variable names are in Polish (working language of the team); this guide and the report are in
  English.

## 7. Evaluating your own pipeline with the same tools

The protocol (`docs/evaluation_protocol.md` §4–§6) evaluates every method on the same folds. A pipeline (agents, graph
layers, a baseline) only has to produce one ranking file per fold.

1. **Generate the folds** once, from the frozen labels (never after seeing results):
   ```
   python -I -X utf8 scripts/podzialy_buduj.py --etykiety dane/ziarna/ziarna_v0.csv --grupy dane/ziarna/etykiety_grupy.csv --dopasowania dane/ziarna/dopasowania_person.csv --populacja-graf <forum>=<reply graph csv> --wyj dane/folds [--jednostka attck] [--schematy loo,blok,krzywa,dowod,dokument,zerowe]
   ```
   `dane/folds/manifest.json` lists the units and the rejected units with the reason. Each unit has:
   - `folds.csv` with columns `fold_id, schemat, persona, rola, blok, ziaren_blokow`;
   - `population.csv`;
   - `bloki.csv`.

   Personas are `forum:nick`.
2. **Run your method once per fold.** Read **only** the rows with `rola = seed` of that fold, and write
   `rankings/<method>/<unit>/<fold_id>.csv` with columns `persona,wynik` (higher = more likely affiliated). Personas
   without a score may be omitted; they are placed last. Do not read the test rows or the label tables. The reference
   methods do exactly this:
   ```
   python -I -X utf8 scripts/rankingi_bazowe.py --podzialy dane/folds --graf <forum>=<reply graph csv> --wyj dane/rankings [--metody ppr0.5,stopien]
   ```
3. **Evaluate** all methods at once (paired comparisons between them are included):
   ```
   python -I -X utf8 scripts/ocena_podzialow.py --podzialy dane/folds --rankingi dane/rankings --wyj wynik.json --graf <forum>=<reply graph csv> [--cechy features.csv] [--zerowe-metoda ppr0.5] [--na-blok per_actor.csv]
   ```
   - The output JSON contains aggregates only.
   - `--na-blok` writes values per actor id; keep that file local.
   - A missing ranking file for any fold is an error.
   - `--cechy` (`persona,<numbers>`, e.g. post count and tenure) enables the matched-negative comparison.
   - `--zerowe-metoda` runs the full permutation test for a built-in cheap method (needs the scheme `zerowe` in step 1).

A single ranking can also be scored directly with `scripts/ocena_rankingu.py --etykiety … --ranking … --wyj …` (see its
header).

## 8. Full run from an empty data directory

Tested on 2026-11-29 with this version of the repository, from an empty data directory:

```
python scripts/reproduce.py --data-dir <empty directory> --jobs 8
```

- **Wall time ~77 min** (log timestamps). The longest single run, E6 wrong seeds on AntiChat, took 60 min. Download
  and build took ~5 min.
- **Result:** `verify: 0 failure(s), 0 warning(s)`:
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
