# `acquisition` — raw data

Downloads every public source into the data directory (outside the repository). Each module takes the target
directory as its first argument; `reproduce` runs them in the `download` step group.

| Module | Command | Source | Output (in the data directory) |
|---|---|---|---|
| `azsecure.py` | `darkties acquire azsecure` | AZSecure hacker-forum datasets, newest archived copy of each file in the Wayback Machine (CDX API) | `azsecure/raw/<dataset>/*.zip`, `azsecure/MANIFEST.csv` |
| `conti.py` | `darkties acquire conti` | Conti leak (2022) from the repository of Manatova, McGrath and Camp (J. Cybersecurity 2026), pinned to commit `73222516`; only `.json`, `.txt` and the published `.graphml` | `conti/raw/` |
| `doj_press_releases.py` | `darkties acquire doj-press-releases` | DOJ press releases through the official API, filtered by title keywords; releases naming a forum and a pseudonym are listed | `doj_raw.json`, `doj_candidates.json`, `doj_candidates.md` |
| `doj_indictments.py` | `darkties acquire doj-indictments` | DOJ indictments and complaints (PDF) from fixed Wayback timestamps listed in `expected/doj_indictments.csv` | `doj_indictments/<case>/` |
| `ofac.py` | `darkties acquire ofac` | OFAC SDN sanctions list (U.S. Treasury), legacy CSV: `SDN.CSV`, `ALT.CSV`, `SDN_COMMENTS.CSV`; live, no archived copy exists | `ofac/raw/`, `ofac/MANIFEST.csv` |
| `verify_copies.py` | `darkties acquire verify-copies` | a copy of the data directory (e.g. after moving it into an encrypted container): SHA-256 of every file and agreement with the manifests | report on screen; exit code 1 on a difference |

Rationale for the sources and what each contains: [feasibility tests part 1 §2](../../../docs/feasibility_tests_2026-11.md);
the OFAC list and the label sources added later: [part 3 §4, §11](../../../docs/feasibility_tests_2026-12.md).

## Rules

- Downloaded archives and documents (AZSecure, Conti, indictments, OFAC) are made read-only and listed with their
  SHA-256 in a `MANIFEST.csv`; the `verify` step compares them with `expected/`. The DOJ press releases are API
  responses saved as JSON; they are checked indirectly through the seed list built from them.
- Nothing from the data is ever executed; pickle files are never downloaded. Run the modules in isolated mode
  (`python -I`, as `darkties` and `reproduce` do), so that a downloaded file cannot shadow a Python module.
- File downloads go through `darkties.common.download.fetch` (retries with back-off); the DOJ API sweep has its own
  retry loop over result pages. The Internet Archive and the DOJ API are public services: do not run the downloads
  more often than needed.
- The DOJ API and the OFAC list change over time, so a later download can differ from ours; `verify` reports the OFAC
  list as a warning, not a failure ([reproduction guide §6](../../../docs/reproduction.md)).
