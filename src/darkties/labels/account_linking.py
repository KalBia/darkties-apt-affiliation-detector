"""L1 account linking module v0: label pseudonyms -> accounts (forum, author) in AZSecure, with reasons.
Report (part 3): docs/feasibility_tests_2026-12.md §1 (profile slugs §6, new label sources §11).

Usage:
    python -I -X utf8 -m darkties.labels.account_linking --seeds data/seeds/seeds_v0.csv \
        --db data/azsecure/azsecure.sqlite --out data/azsecure/l1_candidates.csv \
        [--constraints data/seeds/l1_constraints.csv] [--order 3] [--seed-matches data/azsecure/seed_matches.csv]

Output: CSV of (seed, account) pairs + `<out without .csv>_summary.txt`. Only nicks, counts and metadata (dates,
subforums), no post content.

Match keys (strongest first; a pair gets the strongest type that matches):
  1 exact          - nick, case-insensitive (as darkties.labels.seed_matching);
  2 normalized     - Latin/Cyrillic letters and digits only, >= 3 characters (exactly the normalisation of
                     darkties.labels.seed_matching, so the result of types 1-2 is a superset of its matches - checked
                     by the regression test, option --seed-matches);
  3 homoglyph      - NFKC + Cyrillic letters similar to Latin ones -> Latin;
  4 translit       - NFKC + transliteration of Cyrillic to Latin (table approximating BGN/PCGN without diacritics
                     [Prediction]; informal variants, e.g. х -> h instead of kh, are caught only by `edit1`);
  5 leet           - 0->o 1->i 3->e 4->a 5->s 7->t @->a $->s before transliteration (when the nick has a letter);
  6 no_digits      - translit key without leading and trailing digits, rest >= 4 characters (appending digits to a
                     nick is common: Perito et al. 2011, p. 9);
  7 edit1          - Levenshtein distance 1 between translit keys, both >= 6 characters; candidates from a
                     "symmetric deletion" index (instead of all-pairs comparison; a similar idea of candidate
                     bucketing: Perito et al., p. 8), then verified by the distance;
  8 slug_truncated - only forums with slugs (below): translit key of the first component of the seed nick (up to the
                     first space, dot, hyphen or non-ASCII character), >= 4 characters, = translit key of the decoded
                     account slug. Weakest type: the first component can be common, so the pair is reported ONLY when
                     the component is rare (I(u) > log2 W, below) - otherwise every "Super ..." would match the
                     account "super" (user decision 2026-12-09).

Forums where the author is stored as the profile URL slug (SLUG_FORUMS: crackingarena, garage4hackers; part 3 §6):
account keys are computed from the raw slug AND from the decoded nick (decode_slug: "_25XX" = double-encoded %XX
in UTF-8, leftover numeric entities "1075;" = &#1075;, named entities "quot/amp/lt/gt" as components).
Measured on the quote pairs (nick in a quote vs author of the post the link points to, quotes.csv of
darkties.graphs.quote_graph, 2026-12-09):
mismatches explained by the normalized/translit key - crackingarena 5 -> 13 of 131 after decoding, garage4hackers
109 -> 124 of 154; truncation to the first component explains another 28 and 15. Rest: accounts merged from several
people, empty names, nick changes - unrecoverable from the nick alone.

Commonness (strength of the identity evidence):
  - authors_with_key - how many (forum, author) pairs in the corpus have this key (the match type of the pair; for
    edit1 the translit key of the account);
  - surprisal_bits - I(u) = -log2 P(u) in a character Markov chain of order n (n-grams) trained on the translit keys
    of all corpus accounts, leaving u itself out (leave-one-out) - method of Perito et al. 2011, pp. 3-4 (they: 5-grams
    on 10 M nicks; here trigrams by default, because the corpus has ~79 k accounts [Prediction]; add-1 smoothing
    [Prediction], the paper gives only the count ratio);
  - p_unique = 1 / (P(u)·(W-1) + 1) - Perito et al., appendix (p. 11); W = 1.93 bn (Internet population, as in the
    paper, p. 11; parameter `--population`);
  - rare <=> I(u) > log2 W ~ 30.8 bits (Perito et al., p. 3: "u identifies uniquely when I(u) > log2 W").
    Measured 2026-12-06: with W = number of corpus accounts (79,038, threshold 16.3) 99% of corpus nicks were "rare",
    because the model underestimates P(u) by 2-5 orders of magnitude (calibration table in the summary); W from the
    paper gives a threshold on the scale at which the authors report surprisal (mean > 35 bits, p. 4). Agreement of
    the scale of our trigram model with their 5-gram one - [Prediction]; sensitivity: `--order 4/5`,
    `--population 79038`.

Account metadata (no content): number of posts, first and last date (dates.date_iso, dates.rid = posts.rowid), posts
without a date, number of subforums, most frequent subforum, share of posts before the public date of the label.

Time-impossibility filter (optional file `actor_id,from,to,source`; ISO dates or their prefixes, e.g. 2019 or
2019-05): all dated posts of the account inside the actor's windows -> `excluded`; some -> flag in the column
`in_window`.

Preliminary verdict (orders the metadata review queue, part 3 §2; not a verdict) [Prediction]:
  excluded - impossible in time;
  strong   - type 1-4, authors_with_key <= --max-authors (default 1), rare, key >= 5 characters;
  medium   - type 1-4 in the other cases or type 5-7 with a rare key;
  weak     - the rest.

Place for stylometry (Konrad, E2a): a similarity function of the account pair added as another verdict column;
with too short a history - "too little text".
"""

import argparse
import csv
import math
import pathlib
import re
import sqlite3
import sys
import unicodedata
import urllib.parse
from collections import Counter, defaultdict

TYPES = ["exact", "normalized", "homoglyph", "translit", "leet", "no_digits", "edit1", "slug_truncated"]
BASE_TYPES = TYPES[:6]  # types from a direct key (index); edit1 and slug_truncated computed separately
RANK = {t: i + 1 for i, t in enumerate(TYPES)}
MIN_LEN = {"normalized": 3, "homoglyph": 3, "translit": 3, "leet": 3, "no_digits": 4}
MIN_LEN_EDIT = 6
MIN_LEN_SLUG = 4
SLUG_FORUMS = {"crackingarena", "garage4hackers"}  # author = profile URL slug (part 3 §6; measured, see above)
_SLUG_PCT = re.compile(r"_25(?=[0-9A-Fa-f]{2})")
_SLUG_NUM_ENT = re.compile(r"(?<![0-9])(\d{2,5});")
_SLUG_NAMED_ENT = re.compile(r"(^|[-_])(quot|amp|lt|gt)(?=[-_]|$)")
_SLUG_SEP = re.compile(r"[\s.\-]|[^\x00-\x7f]")
W_PERITO = 1_930_000_000  # Internet population assumed by Perito et al. 2011, appendix (p. 11)

HOMOGLYPHS = str.maketrans("аеорсухкмтнв", "aeopcyxkmthb")
TRANSLIT = {
    "а": "a",
    "б": "b",
    "в": "v",
    "г": "g",
    "д": "d",
    "е": "e",
    "ё": "e",
    "ж": "zh",
    "з": "z",
    "и": "i",
    "й": "y",
    "к": "k",
    "л": "l",
    "м": "m",
    "н": "n",
    "о": "o",
    "п": "p",
    "р": "r",
    "с": "s",
    "т": "t",
    "у": "u",
    "ф": "f",
    "х": "kh",
    "ц": "ts",
    "ч": "ch",
    "ш": "sh",
    "щ": "shch",
    "ъ": "",
    "ы": "y",
    "ь": "",
    "э": "e",
    "ю": "yu",
    "я": "ya",
    "і": "i",
    "ї": "yi",
    "є": "ye",
    "ґ": "g",
}
LEET = str.maketrans({"0": "o", "1": "i", "3": "e", "4": "a", "5": "s", "7": "t", "@": "a", "$": "s"})


def norm_alnum(s):
    """Normalisation of darkties.labels.seed_matching (letters and digits only) - unchanged, to keep the regression."""
    return re.sub(r"[^0-9a-zа-яё]", "", (s or "").lower())


def _nfkc(s):
    return unicodedata.normalize("NFKC", s or "").lower()


def key_translit(s):
    return re.sub(r"[^0-9a-z]", "", "".join(TRANSLIT.get(c, c) for c in _nfkc(s)))


def key_homoglyph(s):
    return re.sub(r"[^0-9a-zа-яёіїєґ]", "", _nfkc(s).translate(HOMOGLYPHS))


def key_leet(s):
    t = _nfkc(s)
    return key_translit(t.translate(LEET)) if any(c.isalpha() for c in t) else ""


def key_no_digits(s):
    return key_translit(s).strip("0123456789")


KEY_FUNCTIONS = {
    "normalized": norm_alnum,
    "homoglyph": key_homoglyph,
    "translit": key_translit,
    "leet": key_leet,
    "no_digits": key_no_digits,
}


def decode_slug(author):
    """Nick recovered from the profile URL slug (part 3 §6), e.g. 're3z_2540l' -> 're3z@l',
    'quot-vinnu-quot' -> '-vinnu-'."""
    s = author or ""
    if _SLUG_PCT.search(s):
        s = urllib.parse.unquote(_SLUG_PCT.sub("%", s), errors="replace")
    s = _SLUG_NUM_ENT.sub(lambda m: chr(int(m.group(1))) if 32 <= int(m.group(1)) <= 0x10FFFF else m.group(0), s)
    return _SLUG_NAMED_ENT.sub(r"\1", s)


def key_first_component(nick):
    """Translit key of the part of the nick before the first separator (space, dot, hyphen, non-ASCII character);
    empty when the nick has no separator or the component < MIN_LEN_SLUG - then truncation changes nothing or the
    evidence is too weak."""
    s = _nfkc(nick).strip()
    m = _SLUG_SEP.search(s)
    if not m:
        return ""
    k = key_translit(s[: m.start()])
    return k if len(k) >= MIN_LEN_SLUG else ""


def keys(nick):
    """Keys of types 1-6 (empty string = the type does not apply to this nick)."""
    k = {"exact": (nick or "").strip().lower()}
    for kind, f in KEY_FUNCTIONS.items():
        v = f(nick)
        k[kind] = v if len(v) >= MIN_LEN[kind] else ""
    return k


def deletions(s):
    return {s[:i] + s[i + 1 :] for i in range(len(s))}


def levenshtein(a, b):
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        cur = [i]
        for j, cb in enumerate(b, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (ca != cb)))
        prev = cur
    return prev[-1]


class CharModel:
    """Character Markov chain of order n (n-grams), add-1, with leave-one-out (Perito et al. 2011, p. 4)."""

    def __init__(self, training_keys, n=3):
        """training_keys: the key of every account (with repetitions - the population is accounts, so a nick used by
        many accounts weighs more) [Prediction: Perito et al. train on a list of nicks from several services]."""
        self.n, self.ngr, self.ctx = n, Counter(), Counter()
        alphabet = set()
        self.counts = Counter(training_keys)
        for k, c in self.counts.items():
            for g in self._ngrams(k):
                self.ngr[g] += c
                self.ctx[g[:-1]] += c
            alphabet.update(k)
        self.V = len(alphabet) + 1  # + end symbol

    def _ngrams(self, k):
        s = "^" * (self.n - 1) + k + "$"
        return [s[i : i + self.n] for i in range(len(s) - self.n + 1)]

    def bits(self, k, loo=True):
        """-log2 P(k); loo - without one occurrence of k in the counts (Perito et al., p. 4)."""
        gr = self._ngrams(k)
        wl, wc = (Counter(gr), Counter(g[:-1] for g in gr)) if (loo and self.counts[k]) else (Counter(), Counter())
        return sum(-math.log2((self.ngr[g] - wl[g] + 1) / (self.ctx[g[:-1]] - wc[g[:-1]] + self.V)) for g in gr)


class Index:
    def __init__(self, accounts):
        """accounts: list of (forum, author) pairs. On SLUG_FORUMS keys from the raw slug and from the decoded nick
        (the pair enters the index once per key); account_keys and decoded - the decoded form."""
        self.idx = {t: defaultdict(list) for t in BASE_TYPES}
        self.slug = defaultdict(list)  # translit key of the decoded slug -> accounts on SLUG_FORUMS (slug_truncated)
        self.account_keys, self.decoded = {}, {}
        for pair in accounts:
            forum, author = pair
            forms = [author]
            if forum in SLUG_FORUMS:
                d = decode_slug(author)
                if d != author:
                    self.decoded[pair] = d
                    forms.append(d)
            kks = [keys(p) for p in forms]
            self.account_keys[pair] = kks[-1]
            for t in BASE_TYPES:
                for v in dict.fromkeys(kk[t] for kk in kks):
                    if v:
                        self.idx[t][v].append(pair)
            if forum in SLUG_FORUMS and kks[-1]["translit"]:
                self.slug[kks[-1]["translit"]].append(pair)
        self.dels = defaultdict(set)
        for v in self.idx["translit"]:
            if len(v) >= MIN_LEN_EDIT:
                self.dels[v].add(v)
                for w in deletions(v):
                    self.dels[w].add(v)

    def match(self, nick):
        """{(forum, author): (type, key, distance)} - the strongest type for every pair."""
        result = {}
        kk = keys(nick)
        for t in BASE_TYPES:
            if kk[t]:
                for pair in self.idx[t].get(kk[t], ()):
                    result.setdefault(pair, (t, kk[t], 0))
        s = kk["translit"]
        if len(s) >= MIN_LEN_EDIT:
            cand = set()
            for w in deletions(s) | {s}:
                cand |= self.dels.get(w, set())
            for c in sorted(cand):
                if c != s and levenshtein(s, c) == 1:
                    for pair in self.idx["translit"][c]:
                        result.setdefault(pair, ("edit1", c, 1))
        p = key_first_component(nick)
        if p:
            for pair in self.slug.get(p, ()):
                result.setdefault(pair, ("slug_truncated", p, 0))
        return result


def read_constraints(path):
    windows = defaultdict(list)
    if path:
        for r in csv.DictReader(open(path, encoding="utf-8")):
            windows[r["actor_id"]].append((r["from"].strip(), r["to"].strip(), r.get("source", "")))
    return windows


def in_window(d, start, end):
    return start <= d[: len(start)] and d[: len(end)] <= end


def metadata(con, forum, author):
    rows = con.execute(
        "SELECT p.subforum, d.date_iso FROM posts p LEFT JOIN dates d ON d.rid = p.rowid "
        "WHERE p.forum = ? AND p.author = ?",
        (forum, author),
    ).fetchall()
    dates = sorted(d for _, d in rows if d)
    subforums = Counter(s for s, _ in rows)
    return {
        "posts": len(rows),
        "dates": dates,
        "undated": len(rows) - len(dates),
        "subforums": len(subforums),
        "top_subforum": subforums.most_common(1)[0][0] if subforums else "",
    }


def run(seeds_csv, db, out, constraints=None, order=3, population=None, max_authors=1, seed_matches=None):
    con = sqlite3.connect(pathlib.Path(db).resolve().as_uri() + "?mode=ro", uri=True)  # read-only
    try:
        return _run(con, seeds_csv, out, constraints, order, population, max_authors, seed_matches)
    finally:
        con.close()


def _run(con, seeds_csv, out, constraints, order, population, max_authors, seed_matches):
    seeds = list(csv.DictReader(open(seeds_csv, encoding="utf-8")))
    accounts = [
        tuple(r)
        for r in con.execute("SELECT DISTINCT forum, author FROM posts WHERE author IS NOT NULL AND author <> ''")
    ]
    ind = Index(accounts)
    # one key per account (on slug forums - the decoded form), so that an account is not counted twice
    model = CharModel([kk["translit"] for kk in ind.account_keys.values() if kk["translit"]], n=order)
    W = population or W_PERITO
    threshold = math.log2(W)
    windows = read_constraints(constraints)
    meta_cache, rows = {}, []
    for s in seeds:
        for pair, (kind, key, dist) in sorted(ind.match(s["nick"]).items(), key=lambda x: (RANK[x[1][0]], x[0])):
            forum, author = pair
            n_key = len(ind.idx["translit" if kind in ("edit1", "slug_truncated") else kind][key])
            # The model is trained on the translit keys of accounts. Surprisal is computed for the key that is the
            # evidence: types 1-5 and edit1 - the translit key of the account (with leave-one-out, because it is in
            # the training set); no_digits - the shared stem without digits (no leave-one-out, because the stem does
            # not have to be the key of any account).
            kt = key if kind in ("edit1", "no_digits") else ind.account_keys[pair]["translit"]
            bits = model.bits(kt, loo=(kind != "no_digits")) if kt else float("nan")
            klen = len(kt)
            p_u = 2.0 ** (-bits) if bits == bits else float("nan")
            p_uniq = 1.0 / (p_u * (W - 1) + 1) if p_u == p_u else float("nan")
            rare = bits == bits and bits > threshold
            if kind == "slug_truncated" and not rare:
                continue  # user decision 2026-12-09: truncated slug only with a rare component (e.g. "super" - no)
            if pair not in meta_cache:
                meta_cache[pair] = metadata(con, forum, author)
            m = meta_cache[pair]
            pub = (s.get("public_date") or "").strip()
            before = (sum(d[: len(pub)] < pub for d in m["dates"]) / len(m["dates"])) if (pub and m["dates"]) else ""
            actor_windows = windows.get(s.get("actor_id", ""), ())
            n_in = sum(any(in_window(d, a, b) for a, b, _ in actor_windows) for d in m["dates"])
            window_sources = [src for a, b, src in actor_windows if any(in_window(d, a, b) for d in m["dates"])]
            excl = bool(m["dates"]) and n_in == len(m["dates"])
            reasons = []
            if excl:
                verdict = "excluded"
                reasons.append(f"all dated posts inside an impossibility window ({'; '.join(window_sources)})")
            else:
                if RANK[kind] <= 4:
                    conditions = [
                        (n_key <= max_authors, f"accounts with the key {n_key} > {max_authors}"),
                        (rare, f"surprisal {bits:.1f} <= log2 W {threshold:.1f}"),
                        (klen >= 5, f"key {klen} < 5 characters"),
                    ]
                    failed = [desc for ok, desc in conditions if not ok]
                    verdict = "strong" if not failed else "medium"
                    reasons += failed or ["type 1-4, key unique and rare"]
                else:
                    verdict = "medium" if rare else "weak"
                    reasons.append(
                        f"type {kind}, " + ("rare key" if rare else f"surprisal {bits:.1f} <= log2 W {threshold:.1f}")
                    )
                if n_in:
                    reasons.append(f"{n_in} posts inside an impossibility window")
            rows.append(
                {
                    "seed_nick": s["nick"],
                    "actor_id": s.get("actor_id", ""),
                    "group_id": s.get("group_id", ""),
                    "group": s.get("group", ""),
                    "group_type": s.get("group_type", ""),
                    "tier": s.get("tier", ""),
                    "public_date": pub,
                    "forum": forum,
                    "author": author,
                    "author_decoded": ind.decoded.get(pair, ""),
                    "match_type": kind,
                    "key": key,
                    "distance": dist,
                    "authors_with_key": n_key,
                    "surprisal_bits": f"{bits:.2f}",
                    "p_unique": f"{p_uniq:.4f}",
                    "posts": m["posts"],
                    "date_min": m["dates"][0] if m["dates"] else "",
                    "date_max": m["dates"][-1] if m["dates"] else "",
                    "posts_undated": m["undated"],
                    "subforums": m["subforums"],
                    "top_subforum": m["top_subforum"],
                    "share_before_public": f"{before:.2f}" if before != "" else "",
                    "in_window": n_in,
                    "verdict": verdict,
                    "reason": "; ".join(reasons),
                }
            )
    fields = list(rows[0]) if rows else ["none"]
    with open(out, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields, lineterminator="\n")
        w.writeheader()
        w.writerows(rows)
    summary = summarize(rows, seeds, accounts, model, W, threshold, order, seed_matches)
    summary_path = re.sub(r"\.csv$", "", out) + "_summary.txt"
    open(summary_path, "w", encoding="utf-8").write(summary + "\n")
    return rows, summary


def median(x):
    x = sorted(x)
    return x[len(x) // 2] if x else float("nan")


def count_actors(rows, verdicts):
    """Number of distinct actors among the pairs with one of the given verdicts."""
    return len({r["actor_id"] for r in rows if r["verdict"] in verdicts})


def summarize(rows, seeds, accounts, model, W, threshold, order, seed_matches=None):
    bits = {k: model.bits(k) for k in model.counts}
    surpr = list(bits.values())
    L = [
        f"accounts (forum, author) in the corpus: {len(accounts)}; translit keys: {len(model.counts)}; "
        f"seeds: {len(seeds)}",
        f"model: n-grams of order {order}, add-1, leave-one-out, trained on accounts (with multiplicity); W = {W}; "
        f"rarity threshold log2 W = {threshold:.2f} bits; median surprisal of corpus keys {median(surpr):.2f} bits; "
        f"share of corpus keys above the threshold {sum(z > threshold for z in surpr) / max(len(surpr), 1):.3f}",
        f'calibration (keys by the number of accounts m; "other accounts" = m - 1 actually vs P(u)·(N-1) according '
        f"to the model, N = {len(accounts)} corpus accounts; m is inflated by the same person on several forums):",
    ]
    for name, lo, hi in (("m = 1", 1, 1), ("m = 2", 2, 2), ("m = 3–5", 3, 5), ("m ≥ 6", 6, 10**9)):
        kk = [k for k, m in model.counts.items() if lo <= m <= hi]
        if kk:
            L.append(
                f"  {name:<8} keys {len(kk):>6}; median bits {median([bits[k] for k in kk]):6.2f}; "
                f"above threshold {sum(bits[k] > threshold for k in kk) / len(kk):.3f}; median other accounts: "
                f"actual {median([model.counts[k] - 1 for k in kk])}, model "
                f"{median([2 ** -bits[k] * (len(accounts) - 1) for k in kk]):.2g}"
            )
    L.append(f"(seed, account) pairs: {len(rows)}")
    L.append("pairs by type: " + ", ".join(f"{t} {sum(r['match_type'] == t for r in rows)}" for t in TYPES))
    L.append(
        "pairs by verdict: "
        + ", ".join(f"{o} {sum(r['verdict'] == o for r in rows)}" for o in ("strong", "medium", "weak", "excluded"))
    )
    hit = {r["seed_nick"] for r in rows}
    hit_basic = {r["seed_nick"] for r in rows if r["match_type"] in ("exact", "normalized")}
    L.append(
        f"seeds with >= 1 hit: {len(hit)}/{len(seeds)}; with the seed-matching types only (exact, normalized): "
        f"{len(hit_basic)}; new (types 3-7 only): {len(hit - hit_basic)}"
    )
    for o in ("strong", "medium"):
        L.append(f'seeds with >= 1 "{o}" pair: {len({r["seed_nick"] for r in rows if r["verdict"] == o})}')
    L.append("\nby group (actors with a strong / medium / any pair; forums with a strong or medium pair):")
    by_group = defaultdict(list)
    for r in rows:
        by_group[r["group_id"]].append(r)
    for g in sorted(by_group):
        rr = by_group[g]
        forums = {r["forum"] for r in rr if r["verdict"] in ("strong", "medium")}
        L.append(
            f"  {g:<24} {count_actors(rr, ('strong',))} / {count_actors(rr, ('medium',))} / "
            f"{len({r['actor_id'] for r in rr})}; forums: {len(forums)}"
        )
    if seed_matches:
        old = list(csv.DictReader(open(seed_matches, encoding="utf-8")))
        types = {(r["seed_nick"], r["forum"], r["author"]): r["match_type"] for r in rows}
        diff = [r for r in old if types.get((r["seed_nick"], r["forum"], r["author"])) != r["match"]]
        L.append(
            f"\nregression against the seed matching ({seed_matches}): rows {len(old)}; in L1 with the same type "
            f"{len(old) - len(diff)}; differing {len(diff)}"
        )
        L += [f"  differing: {r['seed_nick']} @ {r['forum']} / {r['author']} ({r['match']})" for r in diff]
    return "\n".join(L)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--seeds", required=True)
    ap.add_argument("--db", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--constraints")
    ap.add_argument("--order", type=int, default=3, help="n-gram order of the character model (Perito et al.: 5)")
    ap.add_argument(
        "--population", type=int, help="W in the formulas of Perito et al.; default 1.93 bn as in the paper (p. 11)"
    )
    ap.add_argument("--max-authors", type=int, default=1)
    ap.add_argument(
        "--seed-matches", help="CSV from darkties.labels.seed_matching for a pair-by-pair comparison (regression)"
    )
    a = ap.parse_args(argv)
    _, summary = run(a.seeds, a.db, a.out, a.constraints, a.order, a.population, a.max_authors, a.seed_matches)
    print(summary)


if __name__ == "__main__":
    sys.exit(main())
