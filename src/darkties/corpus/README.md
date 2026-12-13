# `corpus` — the AZSecure forum corpus

Turns the downloaded AZSecure dumps into one SQLite database that every later step reads. The database contains post
content and stays in the data directory (never in the repository); the modules print only counts and patterns.

| Module | Command | What it does | Output |
|---|---|---|---|
| `azsecure_sqlite.py` | `darkties corpus build` | streams the MySQL dumps and CSV files inside the ZIP archives (nothing extracted to disk, nothing executed) into one `posts` table with unified columns: forum, post and thread id, thread title, subforum, author and author metadata, raw date, position in the thread, flattened text; the HTML column is skipped | `azsecure/azsecure.sqlite` (12 forums, 671,585 posts) |
| `dates.py` | `darkties corpus dates` | parses the raw post dates (English and Russian formats, relative dates such as "Yesterday") into ISO dates with their precision; prints parse coverage, unknown patterns and two checks (month/day order, truncated threads) | table `dates` in the same database |

Notes on the data: [feasibility tests part 1 §2 and §4](../../../docs/feasibility_tests_2026-11.md). Some dumps keep
only the first page of each thread (threads stop at 20 posts), and two forums (ExeTools, Webkill) have no usable
thread structure, so they get no reply graph.

## Rules

- `archive_members()` decides which member of each archive is read (`.sql` or `.csv`, CSV on duplicates; the forum
  name is the file name without `posts`). Other modules that read the raw archives (quote graph, contact search) use
  the same function, so forum names agree everywhere.
- Relative dates are anchored at the latest absolute date of the same forum, an approximation of the collection date
  (the dataset documentation gives none) marked as a choice without a source in the module.
- Downstream modules open the database read-only where they can and never print post text.
