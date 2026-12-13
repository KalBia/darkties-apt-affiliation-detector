"""Extended pool of DOJ press releases (official API): 32 further title words.

The pool of darkties.acquisition.doj_press_releases (15 words such as "hack", "ransomware", "forum") misses cases
whose title has none of them; this pool adds words about nationalities, extradition, cards, cryptocurrencies,
espionage, sanctions and similar. Together the two pools are searched in full text for the names of the AZSecure
forums by darkties.labels.forum_mentions (feasibility part 3 §11). Fetching, retries and the count check are those of
doj_press_releases.

Usage: python -I -X utf8 -m darkties.acquisition.doj_press_releases_extended <output_dir>
Writes: <output_dir>/doj_raw.json (full records, field `body` included, without duplicates)."""

import sys

from darkties.acquisition.doj_press_releases import fetch_pool, save_pool

WORDS = [
    "Russian",
    "Russia",
    "Ukrainian",
    "Ukraine",
    "Latvian",
    "Estonian",
    "Belarus",
    "Moldova",
    "Romanian",
    "Chinese",
    "Iranian",
    "North Korea",
    "extradited",
    "phishing",
    "identity theft",
    "spam",
    "trojan",
    "virus",
    "bitcoin",
    "cryptocurrency",
    "data breach",
    "bulletproof",
    "intrusion",
    "account takeover",
    "stolen credit",
    "credit card",
    "dark net",
    "online",
    "internet",
    "computer",
    "espionage",
    "sanction",
]


def main():
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    releases = fetch_pool(WORDS)
    save_pool(releases, sys.argv[1])
    print(f"\nsaved {len(releases)} releases -> {sys.argv[1]}")


if __name__ == "__main__":
    main()
