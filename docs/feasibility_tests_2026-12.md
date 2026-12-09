# DarkTies — feasibility tests, part 3 (2026-12-06 … 09): account linking, labels on AZSecure, quote graph, label lock

*Status: exploratory feasibility work before implementation (not results for H1–H5). Part 1:
[`feasibility_tests_2026-11.md`](feasibility_tests_2026-11.md); part 2:
[`feasibility_tests_2026-11_part2.md`](feasibility_tests_2026-11_part2.md). Protocol draft (now v0.1):
[`evaluation_protocol.md`](evaluation_protocol.md). Reproduction: [`reproduction.md`](reproduction.md) — every number
below is produced by a step of `scripts/reproduce.py` (step names in brackets). No forum or chat content is stored in
this repository or printed by the scripts: only handles, identifiers, dates and counts.*

## Summary

1. **An L1 account-linking module** (`l1_laczenie.py`) replaces exact handle matching: transliteration, homoglyphs,
   leetspeak, stripped digits, edit distance 1 and decoded profile slugs, each pair with the rarity of the handle
   (Perito et al., PETS 2011) and a custody-period filter. 214 seed aliases → 262 candidate pairs; 85 aliases have a
   candidate (W1.1: 51), with full regression against W1.1 (78/78 pairs).
2. **The metadata review of the new candidates added one credible actor** — J.P. Morgan (Ransom Cartel) on AntiChat —
   and five possible ones. **The main E2b test still has 0 evaluation units on AZSecure** (no group has two credible
   actors on one forum). The alternative unit "APT personas in general" (all groups of the positive class on one
   forum) has 1 unit: AntiChat, three actors from three groups.
3. **Known contact identifiers (ICQ, Jabber, e-mail) give nothing for the labels**: the profile ICQ field is empty in
   every dump, and none of the 16 DanaBot identifiers or the e-mails of sanctioned TrickBot members occurs in a post.
   The only hit is the support address of a sanctioned VPN service, which is not a positive.
4. **Quotes (variant (a) of the DP[18] reply graph) add about 19% of pairs on AntiChat and RuTor** and 10% on
   WallStreet, but almost no new personas and no new ties between the candidate personas. E6 on the denser graph:
   top-50 precision about 0.02 lower, conclusions unchanged.
5. **Labels and graphs are locked by checksum** (`verify` fails on any change), and a time-window graph tool for
   E3/E5 reproduces every full graph byte for byte when no window is set.

## 1. L1 account linking `[tests_l1_linking, l1_linking]`

DP 1.1 defines L1 as "same account" links. Part 1 matched seed aliases to forum authors only exactly or after removing
punctuation (W1.1). The module adds the variants that appear in the label documents and on Russian-language forums,
in order of strength (a pair keeps its strongest type): exact; normalised (as W1.1, so W1.1 is a strict subset — checked
pair by pair on the data, 78/78); Cyrillic homoglyphs; transliteration (BGN/PCGN-like, no diacritics); leetspeak;
digits stripped at the ends (Perito et al. report appended digits as common, p. 9); Levenshtein distance 1 for keys of
≥ 6 characters (candidates from a symmetric-deletion index); and, on forums that store the author as a profile slug,
the decoded slug (§6).

**Rarity of a handle** is the evidence strength. Following Perito et al. (PETS 2011, read in full), I(u) = −log₂ P(u)
under a character Markov model trained on all 79,038 accounts of the corpus (trigrams, add-one smoothing,
leave-one-out), and a handle is *rare* if I(u) > log₂ W. The model orders handles well — median surprisal falls
monotonically from 33.8 bits (keys used by one account) to 17.3 bits (≥ 6 accounts) — but underestimates absolute
probabilities by 2–5 orders of magnitude. With W = the number of accounts (threshold 16.3 bits), 99% of all handles
were "rare", including common words and first names. With W = 1.93 billion, as in the paper (appendix, p. 11), the
threshold is 30.85 bits, on the scale on which the paper reports surprisal (mean > 35 bits, p. 4). Sensitivity of the
number of "strong" pairs: 12 (trigrams, default), 13 (4-grams), 9 (5-grams), 25 (W = 79,038).

**Custody filter.** Periods in which an actor could not have posted (from DOJ releases; `inputs/l1_ograniczenia.csv`)
exclude accounts whose dated posts all fall inside the period: 2 pairs (Boa, bad_b), as already argued in part 1 (b0).

| Quantity (`<data>/azsecure/l1_kandydaci_podsumowanie.txt`) | Value |
|---|---|
| candidate pairs (alias, account) | 262 |
| by type | exact 56, normalised 22, homoglyph 1, transliteration 3, leet 21, digits stripped 81, edit distance 1 78, truncated slug 0 |
| preliminary rating (orders the review queue, not a verdict) | strong 12, medium 87, weak 161, excluded 2 |
| aliases with ≥ 1 candidate | 85 / 214 (types of W1.1: 51; only new types: 34) |

## 2. Metadata review of the new candidates

As in part 1 (b0): number of posts, rank, join date, forum sections and thread titles — no post content. Every
candidate above the rarity threshold was reviewed on metadata, including variants of dictionary words (a first pass
that dismissed those on the handle alone was wrong and was redone). Outcomes in `inputs/dopasowania_person.csv`
(16 rows: 6 credible, 8 possible, 2 excluded), which is the match file of the fold generator.

- **New credible:** JPMorgan and J.P.MORGAN on AntiChat → J.P. Morgan (Ransom Cartel; per the DOJ release of
  2024-08-12, sold "loads" and "bots" on Russian-language forums since 2005).
- **New possible:** ronald22 (WallStreet, DanaBot affiliate), best4best (CrackingArena, Infraud), JPM0RGAN (RuTor,
  Ransom Cartel), 1nf3c7ed (AntiChat, Infraud), Renegade5408 (WallStreet, Infraud).
- The remaining candidates are weak (common words with a different activity profile, or a single post).

These ratings are working artefacts derived from public documents and metadata, not attributions.

## 3. Group categories and E2b units `[e2b_units_a63_*]`

Decision 7 (broad APT definition, protocol §3.1) is implemented as a `kategoria` column in `etykiety_grupy.csv`:
`apt` (9 groups: APT27, Conti/TrickBot, TrickBot, DanaBot, fxmsp, LockBit, Ransom Cartel, the telecom extortion case,
Yahoo/FSB), `wspolpraca` (4: GozNym, SpyEye, Thanos, the Alipako botnet — counted as L2) and `poza` (6 carding
communities, forums and markets — not positives). The seed list is unchanged (same checksum). The fold generator has a
new unit `klasa` (all `apt` + `wspolpraca` groups of one forum, "APT personas in general") and a scheme `grupa` (leave
one group out); an actor in two groups joins them into one block, so no alias leaks between seeds and test.

| Variant (population: reply graphs of 10 forums) | Units | Detail |
|---|---|---|
| group × forum, credible, L3 (protocol v0) | **0** | one block each: AntiChat × DanaBot, AntiChat × Ransom Cartel |
| group × forum, credible + possible, L2 + L3 | **0** | one block in each of 7 group × forum pairs |
| class, credible, L2 + L3 | **1** | AntiChat: EoGeneo (DanaBot), JekaProf (GozNym), JPMorgan (Ransom Cartel) |
| class, credible + possible | **1** | as above; one block each on DamageLab, ExeTools, RuTor, WallStreet |
| class including `poza` (sensitivity only) | 3 | AntiChat, DamageLab, WallStreet |

No ranking was run on the class unit: folds are frozen before any result on real labels, and one unit with three
actors (three folds, one test persona among ~27.9 thousand AntiChat personas) is a case study, not a test with useful
power (part 2 §9: 20–69% power with 2–3 actors even for a cohesive injected group). Switching the main unit from
"members of one group" to "personas of any group of the class" would change the research question (team decision).

## 4. Contact identifiers (A6.4) `[tests_contact_fields, tests_contact_search, contact_fields, ofac, ofac_contacts, contact_search]`

A persistent contact identifier is stronger evidence of identity than a handle; the DanaBot complaint (2:22-mj-00829,
pp. 21–22) itself links two personas to the administrator through a shared ICQ number and e-mail. We searched for
*known* identifiers only, and print only (forum, author, identifier, post id, date).

- **Profile fields:** the only contact column is `authorICQ`, present in 6 dumps (AntiChat, CrackingArena,
  CrackingFire, DamageLab, ExeTools, Garage4Hackers) and **empty in all of them**; the CSV dumps have no contact fields.
- **Identifiers:** 16 from the DanaBot complaint (1 ICQ, 3 e-mail, 12 Jabber; each checked on the PDF page image,
  because the text layer misread digits; `inputs/kontakty_reczne.csv`), and 114 e-mail addresses from 39 of the 371
  entries of the OFAC CYBER programmes (19 for actors in our tables: TrickBot members and LockBitSupp). The Conti leak
  has no full Jabber IDs (names without domains).
- **Search** in plain text, HTML, signature and thread title of all 12 forums, 130 identifiers: **1 hit** — the
  support address of a sanctioned VPN service, posted by its own account on AntiChat (2 posts, 2014–2017). It is a
  service provider not tied to any labelled group, so **not a positive** (protocol §3.1). DanaBot and TrickBot
  identifiers: 0.
- Limits: AZSecure ends in 2018, most identifiers are later (DanaBot 2018+, OFAC 2023+), and the forum where the
  DanaBot identifiers were used (Exploit) is not in AZSecure. The OFAC list is downloaded live and changes over time;
  our copy is from 2026-12-06 (`scripts/expected/ofac.csv`), and a later download is reported as a warning.

## 5. Quote graph (A7) `[tests_quotes, a7_quote_structure, a7_quotes, a7_impact, e6_*_ab, e6_ab_comparison]`

DP[18] (Pastrana et al., RAID 2018, §4.2) defines a reply edge V → W in two forms: (a) V explicitly quotes a post of
W, (b) V replies in a thread started by W. Part 1 built only (b). A structure probe (tag skeletons, text masked)
found four engine families plus SMF; the parser counts top-level quotes only (a nested quote links other people than
the post author) and resolves W (1) from the post id in the attribution link, else (2) from the quoted handle if that
account posted earlier in the same thread; a handle with no earlier post in the thread is kept out of the graph.

**Independent check:** where a quote has both a link and a handle, the handle equals the author of the linked post in
99.6% (AntiChat), 99.2% (CrackingFire), 100% (SilkRoad), 91.5% (RuTor), 81.5% (CrackingArena) and 77.6%
(Garage4Hackers) of cases. The disagreements are how the archive stores authors (profile slugs, prefixes, renamed
accounts — §6), not wrong links. In Xakepok and DamageLab, posts with a quote are truncated at the quote header in the
archive itself (Xakepok: 15,436 of 15,518), so those forums have almost no quote edges.

**Effect** (`<data>/azsecure/a7_wplyw.txt`): undirected pairs +18.5% on AntiChat, +19.7% on RuTor, +10.0% on
WallStreet, ≤ 5.5% elsewhere; 0–2 new personas per forum. Between candidate personas (credible and possible matches)
no new direct tie appears; the only change is one distance on WallStreet (3 → 2).

**E6 on the union graph (ab)** — the same Conti injection with the denser host graph: mean change of top-50 precision
(ab − b) −0.016 (RuTor) and −0.017 (AntiChat) for PPR α = 0.5; the largest mean drop is −0.035 (common neighbours,
RuTor), because a denser background adds chance common neighbours; DOJ role seeds still give 0.96–1.0; the ordering of methods is unchanged (`<data>/conti/e6_ab_porownanie.txt`). This
measures only the cost of a denser background: the visibility of the group's own ties is fixed in the injection.

## 6. Profile slugs `[tests_l1_linking]`

On CrackingArena and Garage4Hackers the author field is the URL slug of the profile, not the displayed handle:
characters outside ASCII are double percent-encoded (`_2540` for `@`; Cyrillic as UTF-8), numeric entities lose their
`&#`, named entities remain as words (`quot`), and on both forums the slug can be cut at the first space, dot, hyphen
or non-ASCII character. Measured on the quote pairs of §5 (handle in the quote vs author of the linked post),
decoding explains 13 instead of 5 of 131 disagreements on CrackingArena and 124 instead of 109 of 154 on
Garage4Hackers; truncation explains another 28 and 15. The rest are an account shared by several people, empty author
fields and renamed accounts. The L1 module now indexes both the raw and the decoded form on these two forums
(only there — elsewhere an `_lt` in a handle is part of the handle), and matches a seed's first word to a truncated
slug only when that word is itself rare (I(u) > log₂ W): otherwise every "Super X" would match an account "super".
On today's seeds the slug handling adds no new pair; it matters for corpora with the same forum software.

## 7. Time-window graphs `[tests_graph_windows, graph_windows_regression]`

E3 (temporal holdout) and E5 (cross-forum) need graphs restricted to a period. `grafy_okno.py` builds (b), (a) and (ab)
for any window [from, to] (ISO prefixes, both ends inclusive). An edge is an event dated by the replying or quoting
post; the thread starter is taken from the whole history, so a reply inside the window to an older thread counts.
Posts without a date are left out when a window is set and counted in the report (AntiChat 3,674, CrackingFire 786,
RuTor 3; all other forums are fully dated). Without a window the tool reproduces all 34 full graph files of
`w12_graf.py` and `a7_cytaty.py` byte for byte (checked on the data by `graph_windows_regression`).

## 8. Label lock and graph checksums `[verify]`

Week 2 of the team plan asks for the final corpus and label tables locked by checksums. Implemented in the existing
verification: `scripts/expected/derived.json` holds `labels_lock_sha256` for all 9 hand-made inputs and
`graphs_sha256` for the 34 graph files of AZSecure; `verify` **fails** if a file in `inputs/` or in the data directory
differs, if `inputs/` contains an unlocked file, or if a graph differs. Changing a label therefore means re-locking in
the same commit (after v1: plus an entry in the deviation log, protocol §13). The corpus itself was already locked
(raw-file checksums, post counts). Results that depend on live sources (DOJ API, OFAC list) or on library versions are
checked as warnings, as before.

## 9. Assumptions without a literature source (new in part 3)

- L1: transliteration table, the order of match types, the rating thresholds (strong/medium/weak) and add-one
  smoothing — orderings for a human review, with the sensitivity table in §1.
- Slug decoding rules and the rarity condition for truncated slugs (§6) — derived from measurement, not literature.
- Time windows: edge date = date of the replying post; thread starter from the whole history (§7).
- A handle shared by two actors in OFAC notices ("Bentley") is assigned by the number of the entry's aliases already
  attributed to each actor.

## 10. Decisions needed from the team (updated)

1. **Role of AZSecure (decision 3).** After L1, the metadata review and the contact search, the main E2b unit
   (members of one group on one forum) still does not exist on AZSecure. Options: AZSecure as a test bed only
   (mechanics, E6) until CrimeBB; or the class unit "APT personas in general" (1 unit, 3 actors) — which changes the
   research question.
2. Still open from the protocol (§14): primary metric, seed/test scheme, FP-budget metric for H3, content version of
   E6, owners of E2a, E5, E7.

## References (new in part 3)

- Perito, Castelluccia, Kaafar, Manils — *How Unique and Traceable Are Usernames?*, PETS 2011, LNCS, pp. 1–17,
  doi:10.1007/978-3-642-22263-4_1 (DP[20]; read in the arXiv version 1101.5578v3).
- Pastrana, Hutchings, Caines, Buttery — *Characterizing Eve: Analysing Cybercrime Actors in a Large Underground
  Forum*, RAID 2018, LNCS, pp. 207–227, doi:10.1007/978-3-030-00470-5_10 (DP[18]; §4.2 variant (a) implemented here).
- U.S. Department of the Treasury, OFAC — Specially Designated Nationals list, legacy CSV export (downloaded
  2026-12-06).
- DanaBot criminal complaint, case 2:22-mj-00829 (C.D. Cal.), 2022-03-01.
