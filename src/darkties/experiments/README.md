# `experiments` — semi-synthetic tests, quote-graph impact, E6

Feasibility experiments that check the ranking mechanics before real labels allow the main test: a known group is
placed into a real forum graph and the methods have to find it from a few seeds. E6 is the robustness experiment of
the design proposal (DP 4.6); its results are always reported separately, never as the headline.

## Synthetic group and quote graph

| Module | Command | What it does | Output (in the data directory) |
|---|---|---|---|
| `synthetic_injection.py` | `darkties experiments synthetic-injection` | a synthetic regular group in a forum reply graph, either attached as new nodes with g edges to the host (SybilRank, NSDI 2012) or embedded among existing personas (planted partition); seed-based ranking with PPR, shortest path, common neighbours and centrality; top-k precision with an exact permutation test, AUC | `azsecure/synthetic_injection_*.csv` |
| `synthetic_injection_summary.py` | `darkties experiments synthetic-injection-summary` | summary tables of the runs above and an internal check of the random ranking | `azsecure/synthetic_injection_*_summary.txt` |
| `quote_impact.py` | `darkties experiments quote-impact` | what the quote graph (a) adds to the reply graph (b): nodes, pairs, largest component, degrees of and distances between the reviewed personas | `azsecure/quote_impact.txt` |

Method and results: [feasibility tests part 1 §5](../../../docs/feasibility_tests_2026-11.md) (synthetic group),
[part 3 §5](../../../docs/feasibility_tests_2026-12.md) (quote graph).

## E6: the Conti structure in a forum graph (`e6/`)

The tie graph of the Conti group, rebuilt from the leaked logs ([`graphs/conti_graph.py`](../graphs/conti_graph.py)),
is embedded among real personas of a forum reply graph: every member is mapped to a forum persona, the member's ties
become edges with a given visibility, and the methods rank the forum from seeds. Structure only — no chat content.

| Module | Command | What it does | Output (in `conti/`) |
|---|---|---|---|
| `injection.py` | `darkties experiments e6-injection` | the injection and the ranking: whole group or 30 members, tie visibility q (uniform) or depending on the position in the group, member → persona mapping random or by activity; seeds: the four personas whose roles DOJ named, all Conti seeds of the seed list that are graph members, or random sets of 1–10 members | `e6_<forum>.csv`, variants `e6_<forum>_{activity,role}.csv`, union-graph host `e6_<forum>_ab.csv` |
| `summary.py` | `darkties experiments e6-summary` | summary tables and an internal check of the random ranking | `e6_*_summary.txt` |
| `analysis.py` | `darkties experiments e6-analysis` | paired comparison of PPR and shortest path (sign flips, Holm), the axis "visible internal degree", seed quality (centrality vs result), repeatability | `e6_analysis.txt` |
| `robustness.py` | `darkties experiments e6-robustness` | do the conclusions survive activity-matched mapping and role-dependent visibility | `e6_robustness.txt` |
| `seed_noise.py`, `seed_noise_analysis.py` | `darkties experiments e6-seed-noise`, `e6-seed-noise-analysis` | label noise on the input side: part of the seeds replaced by random unlabelled personas or by forum hubs | `e6_noise_*.csv`, `e6_noise_analysis.txt` |
| `protocol.py`, `protocol_summary.py` | `darkties experiments e6-protocol`, `e6-protocol-summary` | the injected structure evaluated exactly like E2b: fold generator and runner, leave one actor out on the labelled Conti members, the other members unlabelled; also the calibration of the conditional against the full permutation test | `e6p_*.csv` (+ `_comparisons.csv`), `e6p_summary.txt`, `e6p_calibration*.csv` |
| `quote_host_comparison.py` | `darkties experiments e6-quote-host` | E6 with the reply graph (b) vs the union graph (ab) as host | `e6_ab_comparison.txt` |

Method and results: [feasibility tests part 1 §6](../../../docs/feasibility_tests_2026-11.md) (base runs),
[part 2 §3, §4 and §9](../../../docs/feasibility_tests_2026-11_part2.md) (robustness, wrong seeds, E6 through the
protocol), [part 3 §5](../../../docs/feasibility_tests_2026-12.md) (union graph as host); protocol §9.

## Rules

- Injected structures are embedded among **existing** personas, and degree is always reported as a reference method:
  new nodes attached to the host made a group look detectable through degree alone.
- Parameters of the published runs (forums, mappings, visibilities, repetitions, permutations) are in
  `configs/reproduce.toml`; a changed value is a different experiment, and `verify` then reports other checksums.
- Every run seeds its own random generator, so parallel runs (`reproduce --jobs`) give identical files.
- Choices without a literature source are marked in the modules and listed in the feasibility reports
  ("Assumptions without a literature source").
