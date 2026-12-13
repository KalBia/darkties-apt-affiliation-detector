# DarkTies: Detecting APT-Affiliated Actors in Underground Forums

DarkTies (darkties-apt-affiliation-detector) is a research project proposing the design, implementation, and evaluation of a **passive, agentic system** that ingests archived underground-forum data, builds interaction graphs over forum personas, infers communities and user roles, and produces a **graded APT-affiliation score** for each persona, seeded by known APT-linked usernames. The system analyzes already-collected corpora (e.g., CrimeBB, AZsecure archives) and never interacts with forum users.

- **Team:** Kalina Bialek, Konrad Majewski, Igor Woźniak
- **Supervisor:** Mateusz Bednarczyk
- **Institution:** Warsaw University of Technology, Faculty of Computer Science, Intelligent Systems specialization
- **Date:** November 2026 - February 2027
- **Full specification:** [`docs/design_proposal.pdf`](docs/design_proposal.pdf)
- **Annotated bibliography:** [`docs/literature_review.md`](docs/literature_review.md)

## Motivation

Underground hacking forums are a documented early-warning source for cyber threats: analysis of 88 million forum posts showed that over 60% of threat-relevant keywords appear in forum discussions before professional security reports. Yet APT groups use these forums in a narrowly purposive way - recruiting partners, selling malware-as-a-service and network access, trading compromised data - and industry investigations have identified forum usernames of nearly twenty known APT groups. Meanwhile, peer-reviewed APT research profiles groups from historical incidents and technical artifacts (malware samples), not from forum behavior. The intersection - **behavioral analysis of forum users to detect affiliation with known APT actors** - is largely unoccupied. DarkTies targets exactly that question: which members of the wider underground population are likely cooperating with, or belonging to, known APT groups?

## The affiliation construct

Affiliation is decomposed into three levels, each with a different evidence threshold:

| Level | Claim |
| --- | --- |
| **L1 - Identity match** | Two nicknames refer to the same person |
| **L2 - Cooperation** | Two personas interact in a way consistent with operational collaboration |
| **L3 - Membership** | A persona belongs to a named APT group |

Every label is graded into one of three **confidence tiers** with documented provenance:

- **Gold** - law-enforcement-endorsed links (indictments, prosecution records); internal group records such as the Conti leaks (Feb 2022) for membership.
- **Silver** - vendor-attributed personas (e.g., APT forum usernames from industry investigations).
- **Bronze** - entity-level evidence (mentions of APT tooling/actor names), used only to anchor the entity-recognition layer, not as persona labels.

## Research questions and hypotheses

- **RQ1** - Can a persona's behavioral and structural footprint distinguish APT-affiliated actors from the general underground population?
- **RQ2** - Which signals (community position, inferred role, interaction proximity to seed personas, LLM-extracted textual signals) carry the affiliation signal, and how do they combine?
- **RQ3** - Does a multi-agent LLM pipeline that adaptively selects and weighs signals per persona rank affiliated personas better than fixed, non-agentic scoring from the same signals?
- **RQ4** - Can the system surface affiliated personas before their public attribution (actionable early warning)?

Hypotheses H1–H5 (discrimination, lead time, agentic advantage, component necessity, cross-forum transfer) are each mapped to a dedicated experiment in the proposal (Table 1 therein).

## Evaluation plan (E1–E7)

- **E1** - Data and ground-truth protocol; tiered labels with documented provenance; frozen evaluation protocol; worst-case label-noise analysis.
- **E2a** - Component-wise validation against denser subtask ground truth (role detection, key-actor ranking, related-account identification).
- **E2b** - Affiliation ranking (tests H1): top-k precision at k = 10/50/200, PR curves, nDCG, permutation tests.
- **E3** - Temporal holdout and lead time (tests H2): tune only on pre-cutoff data and labels, measure median lead time between first flag and public attribution.
- **E4a** - Baselines (tests H3): graph proximity, content similarity via domain embeddings, centrality - run early as a design check.
- **E4b** - Ablations (tests H4): remove community detection, then role inference.
- **E5** - Cross-forum transfer (tests H5): calibrate on one forum, evaluate unchanged on a held-out forum.
- **E6** - Robustness: semi-synthetic injection of real APT communication traces (reported separately, never as headline) and label-noise sensitivity.
- **E7** - Analyst adjudication: blinded human review of evidence dossiers for unlabeled flagged personas, agreement reported with Cohen's κ.

## Ethics and scope

- Core experiments use **archived research corpora only**; the system is passive.
- Outputs are **probabilistic risk scores over personas, not assertions over persons**; no named individuals are published; live scraping is an optional, ethics-approved extension, not the core method.
- Explicit risk-of-harm analysis: mislabeling a pseudonymous user as APT-affiliated could expose them to retaliation, so all outputs carry calibrated uncertainty.

## Expected contributions

1. The first peer-reviewed system for APT-affiliation analysis of underground forum users.
2. A documented, reusable evaluation protocol for LLM-driven behavioral analysis of underground forums (partially filling the benchmark gap identified in the reviews).
3. Empirical evidence on the relative contribution of structural, behavioral, and content signals to the affiliation task.

## Documentation

- [Design proposal](docs/design_proposal.pdf) — problem, hypotheses H1–H5, experiments E1–E7, schedule
- [Literature review](docs/literature_review.md) — annotated table of related papers, aligned with the proposal
- Feasibility tests: [part 1](docs/feasibility_tests_2026-11.md) (data, labels, graphs, semi-synthetic tests, E6 on
  the Conti structure), [part 2](docs/feasibility_tests_2026-11_part2.md) (evaluation tooling, E6 robustness and seed
  noise, E6 through the protocol), [part 3](docs/feasibility_tests_2026-12.md) (account linking, contact identifiers,
  quote graph, time windows, label lock, new label sources)
- [Evaluation protocol](docs/evaluation_protocol.md) — v0.1 draft for E1, E2b and E6 and the parts shared with E3–E5
  (not frozen yet)
- [Reproduction guide](docs/reproduction.md) — data handling, every reproduction step, how to evaluate your own
  pipeline with the same folds and metrics
- [Package overview](src/darkties/README.md) — what each part of the code does, in pipeline order
- [Contributing](CONTRIBUTING.md) — setup, branches and pull requests, checks, data rules

## Current state

Before building the agentic pipeline we checked the three things most likely to stop the project: data access,
labels and statistical power. In short (details and numbers in the three feasibility reports):

- **Data is available**: the AZSecure hacker-forum archives recovered from the Internet Archive (12 forums, 671,585
  posts), the Conti leak from the repository of a peer-reviewed paper, DOJ press releases and indictments, and the
  OFAC sanctions list. The CrimeBB request has been filed by the supervisor.
- **Labels are the bottleneck**: official attribution gives pseudonyms, but the forums named in it are not in the
  corpora, and state-linked personas in DOJ cases come without any forum. On AZSecure no group has two credible
  actors on one forum, so the main E2b test has no evaluation unit there yet.
- **The ranking mechanics work** on the real communication structure of the Conti group embedded in forum graphs
  (E6), and what decides detectability is how much of a group is present and connected on one forum and how central
  the seeds are.

Implemented in this repository: data acquisition, the forum corpus, labels and account linking, interaction graphs,
reference ranking methods and the evaluation-protocol tools (fold generator, metrics, runner), together with the E6
experiments. The agentic pipeline (communities, roles, LLM-extracted signals) is not implemented yet; it plugs into
the same evaluation through one ranking file per fold ([reproduction guide §7](docs/reproduction.md)).

## Design decisions

| Decision | Why | Where |
|---|---|---|
| **Interaction graph:** reply graph of Pastrana et al. (Characterizing Eve, RAID 2018, §4.2) — (b) V replies in a thread started by W; (a) V quotes a post of W; (ab) their sum; optional time window | method of a paper from the proposal's bibliography, applicable to every AZSecure forum; quotes add about 10–19% of pairs | protocol §2; part 1 §4; part 3 §5, §7 |
| **Labels:** three linked tables (groups, actors, aliases) with tier, level and source page; broad APT definition with group categories `apt` / `collaboration` (L2) / `outside` | aliases of one person must stay one block; state, mixed and financially motivated groups are all in scope (decision 7) | protocol §3.1; reproduction guide §3 |
| **Alias → forum persona** only after a candidate match (L1 account linking: handle variants, rarity, custody periods) and a metadata review without post content | one wrong seed among a few is already ≥ 20% seed noise | protocol §3.3; part 3 §1–§3 |
| **Label lock:** every hand-made input has a SHA-256 in `expected/`; `verify` fails on any change | labels cannot be adjusted after seeing results | protocol §3.5 |
| **Seed / test split:** leave one actor out within a unit (one group on one forum) | 3–10 positives per unit; whole actors are held out so that the test measures membership, not identity linkage | protocol §4 |
| **Primary metric:** R@50, recall of the held-out actor's personas in the top 50 | top-k precision is bounded by the few held-out personas; AUC is reached by degree alone in E6 | protocol §1 |
| **Confirmatory test:** label permutation over the whole procedure; conditional test for expensive pipelines, calibrated on cheap methods; Holm over the confirmatory family | folds are not independent (the seeds of one fold are the test of another) | protocol §6 |
| **Reference methods:** random, degree, shortest path, common neighbours and personalised PageRank (α = 0.5) | PPR is the standard reference in seed-set expansion; in E6 it was never worse than shortest path in the base setting (decision 1) | protocol §8 |
| **Robustness (E6):** the real tie graph of Conti embedded among real forum personas, with random and activity-matched mapping, reduced tie visibility and wrong seeds; always next to the degree baseline | injected structures can look detectable through degree alone | protocol §9; part 1 §6; part 2 §3, §4, §9 |

## Tech stack

| Area | Choice |
|---|---|
| Language and environment | Python 3.12, dependencies pinned exactly and managed with **uv** (`uv.lock`) |
| Graphs and numerics | **networkx**, **numpy**, **scipy**; **scikit-learn** only as an independent check in the tests |
| Command line and automation | **typer** command `darkties` (one command per module) and a **justfile** |
| Configuration | TOML (`configs/reproduce.toml`), read with the standard library |
| Code quality | **ruff** (lint and format), **pytest**, GitHub Actions CI on Linux and Windows |
| Version control | Git and GitHub, pull requests, **Conventional Commits** |
| Data storage | outside the repository (we use an encrypted VeraCrypt container); SQLite for the forum corpus |

## Quick start

```bash
uv sync                                   # .venv/ with the package, the pinned dependencies and the `darkties` command
uv run pytest                             # unit tests on synthetic data (no download)
uv run darkties --help                    # command groups; `uv run darkties <group> --help` lists their commands
uv run darkties reproduce --data-dir data --dry-run   # every reproduction step, nothing is run
uv run darkties reproduce --data-dir data --jobs 8    # full reproduction from an empty data directory (~1.5 h)
just                                      # shortcuts (test, lint, check, reproduce, verify, dry-run), if just is installed
```

Every module also runs directly as `uv run python -I -X utf8 -m darkties.<package>.<module> …`; its arguments are
documented at the top of the module. Before running anything on real data, read
[§1 of the reproduction guide](docs/reproduction.md) (data handling).

## Repository layout

```
├── README.md                        ← this file
├── CONTRIBUTING.md                  ← how to work on the code: setup, branches, checks, data rules
├── .github/
│   ├── workflows/ci.yml             ← CI: lint, formatting check, unit tests (Linux and Windows) on every PR
│   └── pull_request_template.md     ← checklist shown when a pull request is opened
├── pyproject.toml, uv.lock          ← package definition and exact dependency versions (`uv sync`)
├── justfile                         ← shortcuts: `just test`, `just lint`, `just check`, `just reproduce`, `just verify`
├── configs/reproduce.toml           ← parameters of the reproduction steps (forums, repetitions, variants)
├── inputs/                          ← hand-made inputs (label tables: groups, actors, aliases; candidate lists; match file)
├── expected/                        ← published checksums and key numbers used by the verify step
├── docs/
│   ├── design_proposal.pdf          ← full design proposal (problem, hypotheses, experiments)
│   ├── literature_review.md         ← annotated literature table aligned with the proposal
│   ├── feasibility_tests_2026-11.md ← feasibility tests part 1: what we did, why, results, open decisions
│   ├── feasibility_tests_2026-11_part2.md ← part 2: evaluation tooling, E6 robustness, protocol, E6 via protocol
│   ├── feasibility_tests_2026-12.md ← part 3: account linking, contact identifiers, quote graph, label lock
│   ├── evaluation_protocol.md       ← evaluation protocol v0.1 (draft, not frozen)
│   └── reproduction.md              ← how to re-create the data, re-run every analysis, evaluate a pipeline
├── src/darkties/                    ← the Python package (overview: src/darkties/README.md)
│   ├── cli.py                       ← `darkties` command: one command per module, grouped as the packages below
│   ├── reproduce.py                 ← reproduction driver (test → download → build → analyze → verify)
│   ├── common/                      ← shared helpers: downloads with retries, checksums, Holm adjustment
│   ├── acquisition/                 ← downloads: AZSecure (Wayback), Conti leak, DOJ releases and indictments, OFAC
│   ├── corpus/                      ← SQLite corpus of the forum dumps, date normalisation
│   ├── labels/                      ← seed list, seed matching, L1 account linking, contact identifiers
│   ├── graphs/                      ← reply and quote graphs, time windows, Conti graph
│   ├── ranking/                     ← ranking-method interface and registry, forum graph, reference methods
│   ├── evaluation/                  ← fold generator, metrics, fold runner (evaluation protocol)
│   └── experiments/                 ← semi-synthetic injection tests, quote-graph impact, E6 (e6/)
└── tests/                           ← unit tests on synthetic data, command-line smoke tests
```

Each package under `src/darkties/` has its own README with its modules, commands and outputs.

No forum posts or chat contents are stored in this repository (see `.gitignore`); downloaded data stays outside it.
