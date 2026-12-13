# `labels` — seeds, forum accounts and contact identifiers

From the hand-made label tables in `inputs/` to forum personas that can serve as seeds and positives. The tables, the
rules for what counts as a positive and the review procedure are in [evaluation protocol §3](../../../docs/evaluation_protocol.md)
and [reproduction guide §3](../../../docs/reproduction.md).

| Module | Command | What it does | Output (in the data directory) |
|---|---|---|---|
| `seeds.py` | `darkties labels seeds` | validates the three label tables (`labels_groups.csv`, `labels_actors.csv`, `labels_aliases.csv`: columns, allowed values, links between tables, duplicates), adds the Infraud and GozNym pseudonyms from the DOJ sweep, writes the flat seed list; a validation error writes nothing | `seeds/seeds_v0.csv` |
| `seed_matching.py` | `darkties labels match-seeds` | exact and normalised match of seed aliases to forum authors (first, exploratory step) | `azsecure/seed_matches.csv` |
| `candidate_metadata.py` | `darkties labels candidate-metadata` | metadata profile of `NICK@forum` candidates (post count, rank, join date, date range, top subforums and thread titles), for the review by hand | `azsecure/candidate_metadata.txt` |
| `account_linking.py` | `darkties labels link-accounts` | L1 account linking: candidate forum accounts for every alias (exact, normalised, homoglyphs, transliteration, leetspeak, stripped digits, edit distance 1, decoded profile slugs), each with the rarity of the handle and a custody-period filter; orders the review queue, decides nothing | `azsecure/l1_candidates.csv`, `l1_candidates_summary.txt` |
| `profile_contacts.py` | `darkties labels profile-contacts` | contact fields of authors (ICQ, e-mail, Jabber, Skype, …) from the raw dumps; only author, column and value are read | `azsecure/author_contacts.csv` |
| `ofac_contacts.py` | `darkties labels ofac-contacts` | e-mail addresses of OFAC SDN entries of the cyber programs | `ofac/ofac_cyber_contacts.csv` |
| `ofac_pseudonyms.py` | `darkties labels ofac-pseudonyms` | online pseudonyms of persons on the OFAC list (CYBER programs, ALT names without a comma and quoted "a.k.a." in the remarks) that are not yet seeds, in the seed-list format; group from "Linked To:"; real names never written. `link-accounts --seeds` on this file gives their AZSecure candidates | `ofac/ofac_new_pseudonyms.csv`; with L1: `azsecure/l1_candidates_ofac.csv` |
| `contact_search.py` | `darkties labels search-contacts` | searches the posts of the raw dumps for known ICQ / Jabber / e-mail identifiers (from `inputs/manual_contacts.csv` and the OFAC table); prints only matches with forum, author, date and identifier | `azsecure/contact_matches.csv` |
| `forum_mentions.py` | `darkties labels forum-mentions` | names of the 12 AZSecure forums in the full text of the DOJ press releases (both pools), with the pseudonyms and state markers of each release; drug markets counted separately | `doj_extended/forum_mentions.json`, `forum_mentions.txt` |
| `conti_nicks.py` | `darkties labels conti-nicks` | pseudonyms from the Conti leak in the seed-list format, for matching with other corpora | `conti/conti_nicks.csv` |

Results and the reviews: [feasibility tests part 1 §3](../../../docs/feasibility_tests_2026-11.md) (seed matching,
first review), [part 3 §1–§4 and §11](../../../docs/feasibility_tests_2026-12.md) (account linking, review of the new
candidates, contact identifiers, new label sources).

## Rules

- **No real names.** A person is an `actor_id` with pseudonyms; descriptions give the role only. `seeds.py` can also
  check the descriptive columns against a local list of surnames (`<data>/seeds/surname_check.txt`, never in the
  repository).
- **A candidate is not a label.** An alias becomes a forum persona only after a review of the candidate's metadata,
  without post content; the outcome (`credible`, `possible`, `excluded`) goes to `inputs/persona_matches.csv`, which
  the fold generator reads. Only `credible` matches are seeds or positives in the main analysis.
- **Label lock.** Every file in `inputs/` has its SHA-256 in `expected/derived.json`; changing a label means
  re-locking in the same commit with `uv run darkties expected --labels-only` (protocol §3.5).
- Handles, identifiers, dates and counts may be printed and committed; post content never.
