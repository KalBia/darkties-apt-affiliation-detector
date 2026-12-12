"""Tests of the L1 account linking module v0 (l1_linking.py) on a synthetic database. Run:
    python -I -X utf8 scripts/test_l1.py
Prints ALL OK or stops at the first error. At the end a mutation test: deliberately breaks the module and checks that
the tests detect it (rule B2).
"""
import csv, math, os, re, sqlite3, subprocess, sys, tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import l1_linking as L  # noqa: E402

SEED_FIELDS = ["nick", "group", "group_type", "level", "tier", "source", "public_date", "actor_id", "group_id"]
SEEDS = [("Грибник", "g1", "a_grib", ""), ("Bentley", "g1", "a_bent", ""), ("flint", "g2", "a_flint", ""),
         ("abcde", "g2", "a_abc", ""), ("Green", "g3", "a_green", ""), ("Boa", "g3", "a_boa", "2021"),
         ("Partial", "g3", "a_part", "2019"), ("user7", "g4", "a_user", ""),
         # G21 - forums with slugs
         ("Re3z@l", "g5", "a_rez", ""), ("Белый Флаг", "g5", "a_flag", ""), ("vinnu", "g5", "a_vin", ""),
         ("Julius Von", "g5", "a_jul", "")]
SLUG_FLAG = "_25D0_2591_25D0_25B5_25D0_25BB_25D1_258B_25D0_25B9-_25D1_2584_25D0_25BB_25D0_25B01075;"  # Белый-флаг
# (forum, author, post dates)
ACCOUNTS = [("f1", "Gribnik", ["2015-01-01"]), ("f3", "Bentley", ["2016-01-01"]), ("f3", "Ben-tley", ["2016-02-01"]),
            ("f1", "Bеntley", ["2016-03-01"]),  # Cyrillic "е"
            ("f2", "b3ntl3y", ["2016-04-01"]), ("f2", "bentlee", ["2016-05-01"]), ("f1", "flint24", ["2014-01-01"]),
            ("f1", "abcdx", ["2014-01-01"]), ("f1", "green", ["2014-01-01"]), ("f2", "Green", ["2014-01-01"]),
            ("f3", "GREEN", ["2014-01-01"]), ("f1", "Boa", ["2019-05-01", "2019-06-01"]),
            ("f2", "Partial", ["2018-01-01", "2019-03-01", None])]
ACCOUNTS += [("f4", f"user{i}", ["2013-01-01"]) for i in range(300)]
ACCOUNTS += [("crackingarena", "re3z_2540l", ["2015-01-01"]), ("garage4hackers", SLUG_FLAG, ["2015-01-01"]),
             ("garage4hackers", "quot-vinnu-quot", ["2015-01-01"]), ("crackingarena", "julius", ["2015-01-01"]),
             # the same strings on a forum without slugs - decoding and truncation must not apply here
             ("f1", "re3z_2540l", ["2015-01-01"]), ("f1", "julius", ["2015-01-01"])]
WINDOWS = [("a_boa", "2019", "2020", "custody (test)"), ("a_part", "2019-01-01", "2019-12-31", "custody (test)")]


def world(folder):
    db = os.path.join(folder, "t.sqlite")
    con = sqlite3.connect(db)
    con.execute("CREATE TABLE posts (forum, post_id, thread_id, thread_title, subforum, author, author_join_date, "
                "author_membership, author_reputation, post_date_raw, post_seq, content_flat)")
    con.execute("CREATE TABLE dates (rid INTEGER PRIMARY KEY, date_iso TEXT, precision TEXT, relative INTEGER)")
    for forum, author, dates in ACCOUNTS:
        for i, d in enumerate(dates):
            cur = con.execute("INSERT INTO posts VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                              (forum, i, 1, "t", "section_" + forum, author, "", "", "", d or "?", i, "x"))
            con.execute("INSERT INTO dates VALUES (?,?,?,?)",
                        (cur.lastrowid, (d + "T00:00:00") if d else None, "day" if d else None, 0))
    con.commit()
    con.close()
    seeds = os.path.join(folder, "s.csv")
    with open(seeds, "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(SEED_FIELDS)
        for nick, g, a, pub in SEEDS:
            w.writerow([nick, g, "financial", "L3", "gold", "test", pub, a, g])
    cons = os.path.join(folder, "c.csv")
    with open(cons, "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(["actor_id", "from", "to", "source"])
        w.writerows(WINDOWS)
    return db, seeds, cons


def tests():
    # unit keys
    assert L.key_translit("Гриб") == "grib"
    assert L.key_homoglyph("Bеntley") == "bentley" and L.norm_w11("Bеntley") != "bentley"
    assert L.key_leet("b3ntl3y") == "bentley" and L.key_leet("1234") == ""
    assert L.key_no_digits("24flint24") == "flint" and L.keys("ab12")["no_digits"] == ""
    assert L.levenshtein("bentley", "bentlee") == 1 and L.levenshtein("kitten", "sitting") == 3
    # G21: slug decoding (examples from real A7 pairs) and the first component
    assert L.decode_slug("re3z_2540l") == "re3z@l" and L.decode_slug("_2540zazzor_2540") == "@zazzor@"
    assert L.decode_slug(SLUG_FLAG) == "Белый-флаг", L.decode_slug(SLUG_FLAG)
    assert L.norm_w11(L.decode_slug("quot-vinnu-quot")) == "vinnu"
    # the function is aggressive ("Mark_lt" -> "Mark_"), hence used only on SLUG_FORUMS - checked by the f1 account below
    assert L.decode_slug("Mark_lt") == "Mark_"
    assert L.key_first_component("Julius Von") == "julius" and L.key_first_component("SIR.BOSS") == ""
    assert L.key_first_component("Bentley") == "" and L.key_first_component("Грибник") == ""
    # character model: values computed by hand (n = 3, one key "ab", alphabet {a, b, $} -> V = 3)
    m = L.CharModel(["ab"], n=3)
    assert abs(m.bits("ab", loo=False) - 3.0) < 1e-9            # 3 trigrams, each (1+1)/(1+3)
    assert abs(m.bits("ab", loo=True) - 3 * math.log2(3)) < 1e-9  # after removing "ab": each (0+1)/(0+3)

    with tempfile.TemporaryDirectory() as folder:
        db, seeds, cons = world(folder)
        out = os.path.join(folder, "l1.csv")
        rows, summary = L.run(seeds, db, out, constraints=cons)
        pairs = {(r["seed_nick"], r["forum"], r["author"]): r for r in rows}
        kind = lambda n, f, a: pairs[(n, f, a)]["match_type"] if (n, f, a) in pairs else None
        # every key type
        assert kind("Грибник", "f1", "Gribnik") == "translit"
        assert kind("Bentley", "f3", "Bentley") == "exact"
        assert kind("Bentley", "f3", "Ben-tley") == "normalized"
        assert kind("Bentley", "f1", "Bеntley") == "homoglyph"
        assert kind("Bentley", "f2", "b3ntl3y") == "leet"
        assert kind("Bentley", "f2", "bentlee") == "edit1" and pairs[("Bentley", "f2", "bentlee")]["distance"] == 1
        assert kind("flint", "f1", "flint24") == "no_digits"
        # G21: slug forums - keys from the decoded nick; on f1 the same strings are not decoded
        assert kind("Re3z@l", "crackingarena", "re3z_2540l") == "exact"
        assert pairs[("Re3z@l", "crackingarena", "re3z_2540l")]["author_decoded"] == "re3z@l"
        assert kind("Белый Флаг", "garage4hackers", SLUG_FLAG) == "normalized"
        assert kind("vinnu", "garage4hackers", "quot-vinnu-quot") == "normalized"
        assert kind("Julius Von", "crackingarena", "julius") == "slug_truncated"
        assert pairs[("Julius Von", "crackingarena", "julius")]["verdict"] in ("medium", "weak")
        assert kind("Re3z@l", "f1", "re3z_2540l") is None and kind("Julius Von", "f1", "julius") is None
        assert pairs[("Bentley", "f3", "Bentley")]["author_decoded"] == ""
        assert float(pairs[("Julius Von", "crackingarena", "julius")]["surprisal_bits"]) > math.log2(L.W_PERITO)
        # slug_truncated only with a rare component: with W = 2^100 (threshold 100 bits) nothing is rare -> the pair
        # disappears, the other types stay (user decision 2026-12-09)
        rows2, _ = L.run(seeds, db, os.path.join(folder, "l1b.csv"), constraints=cons, population=2 ** 100)
        k2 = {(r["seed_nick"], r["forum"], r["author"]): r["match_type"] for r in rows2}
        assert ("Julius Von", "crackingarena", "julius") not in k2
        assert k2.get(("Re3z@l", "crackingarena", "re3z_2540l")) == "exact"
        # no edit1 for short keys ("abcde" vs "abcdx", 5 characters)
        assert not any(r["seed_nick"] == "abcde" for r in rows)
        # commonness: "green" on three forums -> 3 accounts with the key, not "strong"
        g = [r for r in rows if r["seed_nick"] == "Green"]
        assert len(g) == 3 and all(r["authors_with_key"] == 3 and r["verdict"] == "medium" for r in g)
        # rare, unique, long translit key -> "strong"
        assert pairs[("Грибник", "f1", "Gribnik")]["verdict"] == "strong", pairs[("Грибник", "f1", "Gribnik")]
        # unique in the corpus but predictable nick ("user7" among 300 "userN") - below log2 W -> not "strong"
        u = pairs[("user7", "f4", "user7")]
        assert u["authors_with_key"] == 1 and float(u["surprisal_bits"]) < math.log2(L.W_PERITO) and u["verdict"] == "medium"
        # time filter: all Boa posts inside the window -> excluded; Partial - 1 of 2 dated -> flag, not exclusion
        assert pairs[("Boa", "f1", "Boa")]["verdict"] == "excluded"
        p = pairs[("Partial", "f2", "Partial")]
        assert p["verdict"] != "excluded" and p["in_window"] == 1 and p["posts"] == 3 and p["posts_undated"] == 1
        assert p["share_before_public"] == "0.50" and p["date_min"].startswith("2018-01-01")
        # surprisal: a nick in the corpus style ("userNNN") is less surprising than an unusual one
        model = L.CharModel(list(L.Index([(f, a) for f, a, _ in ACCOUNTS]).idx["translit"]))
        assert model.bits("user77") < model.bits("gribnik")
        # output without post content
        header = open(out, encoding="utf-8").readline()
        assert "content" not in header and "thread_title" not in header
        assert os.path.exists(os.path.join(folder, "l1_summary.txt"))
        # regression: every W1.1 match (the real script) is in L1 with the same type
        w11 = os.path.join(folder, "w11.csv")
        subprocess.run([sys.executable, "-I", "-X", "utf8", os.path.join(HERE, "w11_match_seeds.py"), seeds, db, w11],
                       check=True, capture_output=True)
        old = list(csv.DictReader(open(w11, encoding="utf-8")))
        assert old, "W1.1 matched nothing in the test world - the regression test would be empty"
        for r in old:
            k = (r["seed_nick"], r["forum"], r["author"])
            assert k in pairs and pairs[k]["match_type"] == r["match"], (k, r["match"], pairs.get(k, {}).get("match_type"))


def mutations():
    """Every mutation must make the tests fail."""
    detected = []
    old = L.TRANSLIT["г"]
    L.TRANSLIT["г"] = "x"
    try:
        tests()
    except AssertionError:
        detected.append("transliteration table")
    finally:
        L.TRANSLIT["г"] = old
    old = L.MIN_LEN_EDIT
    L.MIN_LEN_EDIT = 5
    try:
        tests()
    except AssertionError:
        detected.append("edit1 length threshold")
    finally:
        L.MIN_LEN_EDIT = old
    old = L.SLUG_FORUMS
    L.SLUG_FORUMS = old | {"f1"}  # decoding and truncation also on a forum without slugs
    try:
        tests()
    except AssertionError:
        detected.append("scope of slug forums")
    finally:
        L.SLUG_FORUMS = old
    old = L._SLUG_PCT
    L._SLUG_PCT = re.compile(r"(?!x)x")  # %XX decoding switched off
    try:
        tests()
    except AssertionError:
        detected.append("%XX decoding")
    finally:
        L._SLUG_PCT = old
    assert detected == ["transliteration table", "edit1 length threshold", "scope of slug forums", "%XX decoding"], \
        f"mutations not detected: {detected}"
    return detected


if __name__ == "__main__":
    tests()
    print("tests: OK")
    print("mutations detected:", ", ".join(mutations()))
    tests()  # after restoring the module they pass again
    print("ALL OK")
