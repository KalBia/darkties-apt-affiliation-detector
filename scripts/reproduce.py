"""DarkTies — reproduction driver for the feasibility tests (November 2026).

Re-creates the local data set and re-runs every analysis described in docs/feasibility_tests_2026-11.md, then
verifies the result against published checksums and key numbers (scripts/expected/).

Usage (from the repository root; the data directory must be OUTSIDE version control — `dane/` is git-ignored):
    python scripts/reproduce.py --data-dir dane                  # everything: download, build, analyze, verify
    python scripts/reproduce.py --data-dir dane --steps verify   # only checks
    python scripts/reproduce.py --data-dir dane --dry-run        # print the commands, run nothing
    python scripts/reproduce.py --data-dir dane --jobs 8         # independent simulation runs in parallel (8 processes)

Steps: test (unit tests of the evaluation and linking tools, no data) → download (DOJ API, AZSecure via Wayback
Machine, Conti leak from the paper's repository, DOJ indictments via Wayback, OFAC SDN list — live, changes over time)
→ build (SQLite corpus, dates, seed list, Conti graph) → analyze (W1.1, L1 account linking, contact identifiers A6.4,
W1.2, A7 quote graph and its impact, time-window graph regression, W1.3/W1.4, E6 with robustness variants, seed noise
and the quote-graph host, E2b dry run on AZSecure, E6 through the evaluation protocol) → verify (raw files, label lock,
graphs, key numbers). Reports: docs/feasibility_tests_2026-11.md (part 1), docs/feasibility_tests_2026-11_part2.md
(part 2) and docs/feasibility_tests_2026-12.md (part 3); protocol: docs/evaluation_protocol.md.

Hand-made inputs are versioned in the repository (inputs/) and copied into <data>/ziarna/ by the step "inputs":
    etykiety_grupy.csv    groups: id, name, type (finansowa | panstwowa | mieszana), category (apt | wspolpraca | poza;
                          decision 7, protocol §3.1), MITRE ATT&CK id, notes
    etykiety_aktorzy.csv  actors (one row per person, no real names): id, role, document linking the aliases
    etykiety_aliasy.csv   aliases verified by hand in DOJ press releases, indictments and complaints: alias, actor, group,
                          level, tier, channel (forum), document, page, public date, notes. ziarna_buduj.py validates
                          the three tables and writes the seed list; Infraud/GozNym seeds are added automatically
    conti_role_doj.txt    personas whose roles are named in the DOJ TrickBot/Conti release of 2023-09-07
    kandydaci_b0.txt      NICK@forum candidates selected for the metadata review (W1.1)
    kandydaci_w12.txt     NICK@forum candidates reported in the graph statistics (W1.2)
    dopasowania_person.csv  outcome of the metadata review of the W1.1/L1 candidates as input to the fold generator:
                          nick, forum persona, rating (wiarygodne | mozliwe | wykluczone) — working artefact, not an
                          attribution
    l1_ograniczenia.csv   periods in which an actor could not have posted (e.g. custody), from the documents (L1 filter)
    kontakty_reczne.csv   contact identifiers (ICQ, Jabber, e-mail) of DanaBot actors, read from the complaint by hand
An existing file in <data>/ziarna/ is never overwritten; a differing one is reported. All inputs are frozen by
checksum (label lock, scripts/expected/derived.json → labels_lock_sha256; protocol §12): verify fails if any differs.

Each sub-script is run as `python -I -X utf8 <script> ...` (isolated mode: downloaded data cannot shadow modules).
"""
import argparse, csv, hashlib, json, os, re, sqlite3, subprocess, sys, time

HERE = os.path.dirname(os.path.abspath(__file__))
EXP = os.path.join(HERE, "expected")
INPUTS = os.path.join(HERE, "..", "inputs")


def copy_inputs(D):
    """Step "inputs": copy hand-made inputs from the repository into <data>/ziarna/ (never overwrite)."""
    if not os.path.isdir(INPUTS):
        print(f"   no {os.path.normpath(INPUTS)} directory - nothing to copy")
        return 0
    cel = os.path.join(D, "ziarna")
    os.makedirs(cel, exist_ok=True)
    rozne = 0
    for n in sorted(os.listdir(INPUTS)):
        src, dst = os.path.join(INPUTS, n), os.path.join(cel, n)
        dane = open(src, "rb").read()
        if not os.path.exists(dst):
            open(dst, "wb").write(dane)
            print(f"   copied {n}")
        elif open(dst, "rb").read() == dane:
            print(f"   {n}: already present, identical")
        else:
            rozne += 1
            print(f"   WARN {n}: already present and DIFFERENT from inputs/ - not overwritten")
    return 0 if rozne == 0 else 1


def s(name):
    return os.path.join(HERE, name)


def plan(D):
    j = lambda *p: os.path.join(D, *p)
    db = j("azsecure", "azsecure.sqlite")
    seeds = j("ziarna", "ziarna_v0.csv")
    roles = j("ziarna", "conti_role_doj.txt")
    st = []
    # batch: consecutive steps with the same batch name are independent of each other and may run in parallel
    # (--jobs N); every script seeds its own random generator, so the order does not change any result
    add = lambda grp, name, cmd, needs=(), out=None, batch=None: st.append((grp, name, cmd, list(needs), out, batch))
    # test (no data needed): unit tests of the evaluation tools on synthetic data with known answers
    add("test", "tests_ranking_metrics", [s("test_ocena_rankingu.py")], batch="tests")
    add("test", "tests_folds_runner", [s("test_podzialy.py")], batch="tests")
    add("test", "tests_quotes", [s("test_a7.py")], batch="tests")
    add("test", "tests_l1_linking", [s("test_l1.py")], batch="tests")
    add("test", "tests_contact_fields", [s("test_kontakty.py")], batch="tests")
    add("test", "tests_contact_search", [s("test_a64.py")], batch="tests")
    add("test", "tests_graph_windows", [s("test_grafy_okno.py")], batch="tests")
    # download
    add("download", "doj_sweep", [s("doj_sweep.py"), j("doj_2026-11-17")])
    add("download", "azsecure", [s("azsecure_pobierz.py"), j("azsecure")])
    add("download", "conti", [s("conti_pobierz.py"), j("conti")])
    add("download", "doj_akty", [s("doj_akty_pobierz.py"), os.path.join(EXP, "doj_akty.csv"), j("doj_akty")])
    add("download", "ofac", [s("ofac_pobierz.py"), j("ofac")])  # live list: changes over time (verify warns)
    # build
    add("build", "sqlite", [s("azsecure_do_sqlite.py"), j("azsecure")])
    add("build", "dates", [s("azsecure_daty.py"), db])
    etykiety = [j("ziarna", f"etykiety_{t}.csv") for t in ("grupy", "aktorzy", "aliasy")]
    add("build", "inputs", "copy_inputs")  # internal step: inputs/ -> <data>/ziarna/
    add("build", "seeds", [s("ziarna_buduj.py"), j("doj_2026-11-17", "doj_kandydaci.json"), j("ziarna"), seeds], etykiety)
    add("build", "conti_graph", [s("conti_struktura.py"), j("conti", "surowe"), seeds, j("conti")], [seeds])
    add("build", "conti_nicks", [s("conti_nicki.py"), j("conti", "surowe"), j("conti", "conti_nicki.csv")])
    # analyze
    w11 = j("azsecure", "w11_dopasowania.csv")
    add("analyze", "w11_match", [s("w11_dopasuj_ziarna.py"), seeds, db, w11], [seeds])
    # A6.1: L1 account linking (transliteration, homoglyphs, leet, edit distance 1, profile slugs) with rarity of the
    # nick (Perito et al. 2011) and the time-impossibility filter; regression against W1.1 pair by pair
    ogr = j("ziarna", "l1_ograniczenia.csv")
    add("analyze", "l1_linking", [s("l1_laczenie.py"), "--ziarna", seeds, "--baza", db, "--wyj",
                                  j("azsecure", "l1_kandydaci.csv"), "--ograniczenia", ogr, "--w11", w11], [seeds, ogr, w11])
    # A6.4: known contact identifiers (DanaBot complaint by hand; e-mails of OFAC CYBER entries) in profile fields and posts
    kontakty_r = j("ziarna", "kontakty_reczne.csv")
    kontakty_o = j("ofac", "ofac_cyber_kontakty.csv")
    add("analyze", "contact_fields", [s("azsecure_kontakty.py"), j("azsecure"), j("azsecure", "autorzy_kontakty.csv")])
    add("analyze", "ofac_contacts", [s("ofac_kontakty.py"), j("ofac", "surowe"), etykiety[2], kontakty_o],
        [j("ofac", "surowe", "SDN.CSV"), etykiety[2]])
    add("analyze", "contact_search", [s("a64_szukaj_kontaktow.py"), "--azsecure", j("azsecure"), "--baza", db,
                                      "--kontakty", kontakty_r, kontakty_o, "--wyj", j("azsecure", "a64_kontakty.csv")],
        [kontakty_r, kontakty_o])
    # ("@lines", path) = NICK@forum list read when the step runs
    add("analyze", "w11_b0", [s("w11_b0_metadane.py"), db, j("azsecure", "w11_b0_metadane.txt"),
                              ("@lines", j("ziarna", "kandydaci_b0.txt"))], [j("ziarna", "kandydaci_b0.txt")])
    add("analyze", "w12_profile", [s("w12_profil_struktury.py"), db, j("azsecure", "w12_profil_struktury.txt")])
    add("analyze", "w12_graphs", [s("w12_graf.py"), db, j("azsecure", "grafy"), j("azsecure", "w12_graf.txt"),
                                  ("@lines", j("ziarna", "kandydaci_w12.txt"))], [j("ziarna", "kandydaci_w12.txt")])
    # A7: variant (a) of the reply graph (V quotes a post of W) from the HTML column of the raw dumps + union (a)+(b)
    add("analyze", "a7_quote_structure", [s("cytaty_struktura.py"), j("azsecure"), j("azsecure", "a7_struktura_cytatow.txt")])
    add("analyze", "a7_quotes", [s("a7_cytaty.py"), j("azsecure")])
    add("analyze", "a7_impact", [s("a7_wplyw.py"), db, j("azsecure", "grafy"), j("ziarna", "dopasowania_person.csv"),
                                 j("azsecure", "a7_wplyw.txt")], [j("ziarna", "dopasowania_person.csv")])
    # time-windowed graphs (for E3/E5): without a window the tool must reproduce every full graph byte for byte
    add("analyze", "graph_windows_regression", [s("test_grafy_okno.py"), "--dane", j("azsecure")])
    g = lambda f: j("azsecure", "grafy", f"{f}_eve_b.csv")
    gab = lambda f: j("azsecure", "grafy", f"{f}_eve_ab.csv")
    kraw = j("conti", "conti_krawedzie.csv")
    # --- heavy simulation runs: independent of each other (inputs: graphs, Conti edges, seeds), batch "runs" ---
    w13 = []
    for nazwa, extra in (("w13_damagelab", [g("damagelab"), "1,3,10,30,100"]),
                         ("w13_damagelab_osadzony", [g("damagelab"), "1,2,4", "osadzony"]),
                         ("w13_rutor", [g("rutor")]),
                         ("w13_rutor_osadzony", [g("rutor"), "1,2,4", "osadzony"])):
        wyj = j("azsecure", nazwa + ".csv")
        w13.append((nazwa, wyj))
        add("analyze", nazwa, [s("w13_wstrzykiwanie.py"), extra[0], wyj] + extra[1:], batch="runs")
    for forum in ("rutor", "antichat"):  # E6 base runs (part 1 §6)
        add("analyze", f"e6_{forum}", [s("e6_conti_wstrzykniecie.py"), g(forum), kraw, seeds, roles,
                                       j("conti", f"e6_{forum}.csv")], [seeds, roles], batch="runs")
        # A7 step 5: the same E6 with the denser host graph (a)+(b) — cost of the additional quote ties
        add("analyze", f"e6_{forum}_ab", [s("e6_conti_wstrzykniecie.py"), gab(forum), kraw, seeds, roles,
                                          j("conti", f"e6_{forum}_ab.csv")], [seeds, roles], batch="runs")
    # E6 robustness variants (part 2 §3): activity-matched mapping and position-dependent visibility
    warianty = []
    for forum in ("rutor", "antichat"):
        for wariant, extra in (("aktywnosc", ["100", "aktywnosc"]),
                               ("rola", ["100", "los", "rp0.5,rp0.2,rp0.1,rm0.5,rm0.2,rm0.1"])):
            wyj = j("conti", f"e6_{forum}_{wariant}.csv")
            warianty.append(wyj)
            add("analyze", f"e6_{forum}_{wariant}", [s("e6_conti_wstrzykniecie.py"), g(forum), kraw, seeds, roles,
                                                     wyj] + extra, [seeds, roles], batch="runs")
    # E6 part 2 (label noise) on the input side: a fraction of seeds are wrong labels (part 2 §4)
    szum = []
    for forum in ("rutor", "antichat"):
        for odwz in ("los", "aktywnosc"):
            wyj = j("conti", f"e6_szum_{forum}_{odwz}.csv")
            szum.append(wyj)
            add("analyze", f"e6_szum_{forum}_{odwz}", [s("e6_szum_ziaren.py"), g(forum), kraw, seeds, roles, wyj,
                                                       "100", odwz], [seeds, roles], batch="runs")
    # E6 through the evaluation protocol (fold generator + runner; leave-one-actor-out on labelled Conti members)
    e6p = []
    for forum in ("rutor", "antichat"):
        for odwz in ("los", "aktywnosc"):
            wyj = j("conti", f"e6p_{forum}_{odwz}.csv")
            e6p.append(wyj)
            add("analyze", f"e6p_{forum}_{odwz}", [s("e6_protokol.py"), g(forum), forum, kraw, seeds, etykiety[0], wyj,
                                                   "100", odwz, "q1.0,q0.5,q0.2", "cala,los30", "2000", "0"], [seeds],
                batch="runs")
    # calibration of the conditional against the full permutation test (strong and weak signal)
    add("analyze", "e6p_calibration", [s("e6_protokol.py"), g("rutor"), "rutor", kraw, seeds, etykiety[0],
                                       j("conti", "e6p_kalibracja_rutor.csv"), "20", "los", "q0.5,q0.2", "cala", "2000",
                                       "100"], [seeds], batch="runs")
    add("analyze", "e6p_calibration_weak", [s("e6_protokol.py"), g("rutor"), "rutor", kraw, seeds, etykiety[0],
                                            j("conti", "e6p_kalibracja_slaba_rutor.csv"), "40", "los", "q1.0,q0.5",
                                            "los30", "2000", "200"], [seeds], batch="runs")
    # --- summaries and analyses of the runs above (fast) ---
    for nazwa, wyj in w13:
        add("analyze", nazwa + "_summary", [s("w13_podsumuj.py"), wyj], out=j("azsecure", nazwa + "_podsumowanie.txt"))
    for forum in ("rutor", "antichat"):
        for suf in ("", "_ab"):
            add("analyze", f"e6_{forum}{suf}_summary", [s("e6_podsumuj.py"), j("conti", f"e6_{forum}{suf}.csv")],
                out=j("conti", f"e6_{forum}{suf}_podsumowanie.txt"))
    add("analyze", "e6_ab_comparison", [s("e6_ab_porownanie.py")] +
        [x for fo in ("rutor", "antichat") for x in (fo, j("conti", f"e6_{fo}_podsumowanie.txt"),
                                                      j("conti", f"e6_{fo}_ab_podsumowanie.txt"))],
        out=j("conti", "e6_ab_porownanie.txt"))
    add("analyze", "e6_analysis", [s("e6_analiza.py"), j("conti", "e6_analiza.txt"), j("conti", "e6_rutor.csv"),
                                   j("conti", "e6_antichat.csv"), "--conti", kraw])
    add("analyze", "e6_robustness", [s("e6_odpornosc.py"), j("conti", "e6_odpornosc.txt"), "--baza",
                                     j("conti", "e6_rutor.csv"), j("conti", "e6_antichat.csv"), "--warianty"] + warianty)
    add("analyze", "e6_seed_noise", [s("e6_szum_analiza.py"), j("conti", "e6_szum_analiza.txt")] + szum)
    add("analyze", "e6p_summary", [s("e6_protokol_podsumuj.py"), j("conti", "e6p_podsumowanie.txt")] + e6p)
    # E2b dry run on AZSecure: how many evaluation units (group x forum with >= 2 labelled actors) exist today
    dop = j("ziarna", "dopasowania_person.csv")
    for nazwa, fora, extra in (("grupa_id", ("antichat", "damagelab", "rutor"), []),
                               ("attck", ("antichat", "damagelab", "rutor"), ["--jednostka", "attck"]),
                               ("szeroko", ("antichat", "damagelab"), ["--oceny", "wiarygodne,mozliwe",
                                                                       "--poziomy", "L2,L3"])):
        add("analyze", f"e2b_units_{nazwa}", [s("podzialy_buduj.py"), "--etykiety", seeds, "--grupy", etykiety[0],
                                              "--dopasowania", dop] +
            [x for fo in fora for x in ("--populacja-graf", f"{fo}={g(fo)}")] +
            ["--wyj", j(f"podzialy_azsecure_{nazwa}")] + extra, [seeds, dop])
    # A6.3 (part 3): units after L1 and the metadata review, with the group categories of decision 7 and the unit
    # "class" (all apt + collaboration groups on one forum); population = graphs of the 10 forums with a reply graph
    fora10 = ("antichat", "crackingarena", "crackingfire", "damagelab", "garage4hackers", "hackhound", "rutor",
              "silkroad", "wallstreet", "xakepok")
    for nazwa, extra in (("a63_grupa", ["--schematy", "loo"]),
                         ("a63_grupa_szeroko", ["--schematy", "loo", "--oceny", "wiarygodne,mozliwe", "--poziomy", "L2,L3"]),
                         ("a63_klasa", ["--jednostka", "klasa", "--schematy", "loo,grupa", "--poziomy", "L2,L3"]),
                         ("a63_klasa_szeroko", ["--jednostka", "klasa", "--schematy", "loo,grupa", "--poziomy", "L2,L3",
                                                "--oceny", "wiarygodne,mozliwe"]),
                         ("a63_klasa_z_c", ["--jednostka", "klasa", "--schematy", "loo,grupa", "--poziomy", "L2,L3",
                                            "--oceny", "wiarygodne,mozliwe", "--kategorie", "apt,wspolpraca,poza"])):
        add("analyze", f"e2b_units_{nazwa}", [s("podzialy_buduj.py"), "--etykiety", seeds, "--grupy", etykiety[0],
                                              "--dopasowania", dop] +
            [x for fo in fora10 for x in ("--populacja-graf", f"{fo}={g(fo)}")] +
            ["--wyj", j(f"podzialy_azsecure_{nazwa}")] + extra, [seeds, dop])
    return st


def sha(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def verify(D):
    bad, warn = 0, 0
    def chk(ok, msg, hard=True):
        nonlocal bad, warn
        print(("OK    " if ok else ("FAIL  " if hard else "WARN  ")) + msg)
        if not ok:
            bad += hard
            warn += not hard
    for name, sub in (("azsecure.csv", lambda r: os.path.join(D, "azsecure", "surowe", r["zbior"], r["plik"])),
                      ("conti.csv", lambda r: os.path.join(D, "conti", "surowe", r["plik"])),
                      ("doj_akty.csv", lambda r: os.path.join(D, "doj_akty", r["sprawa"], r["plik"]))):
        rows = list(csv.DictReader(open(os.path.join(EXP, name), encoding="utf-8")))
        ok = sum(1 for r in rows if os.path.exists(sub(r)) and sha(sub(r)) == r["sha256"])
        chk(ok == len(rows), f"raw files {name}: {ok}/{len(rows)} sha256 match")
    ofac_man = os.path.join(EXP, "ofac.csv")  # live list (no archived copy): a different download is only a warning
    if os.path.exists(ofac_man):
        rows = list(csv.DictReader(open(ofac_man, encoding="utf-8")))
        sub = lambda r: os.path.join(D, "ofac", "surowe", r["plik"])
        ok = sum(1 for r in rows if os.path.exists(sub(r)) and sha(sub(r)) == r["sha256"])
        chk(ok == len(rows), f"raw files ofac.csv: {ok}/{len(rows)} sha256 match"
            + ("" if ok == len(rows) else " (allowed: the OFAC list changes over time; ours is from 2026-12-06)"), False)
    exp = json.load(open(os.path.join(EXP, "derived.json"), encoding="utf-8"))
    # label lock (protocol §12): hand-made label tables frozen by checksum — in inputs/ and in the data directory
    lock = exp.get("labels_lock_sha256", {})
    chk(bool(lock), f"label lock: {len(lock)} tables in derived.json")
    for wh, kat in (("inputs/", INPUTS), ("<data>/ziarna/", os.path.join(D, "ziarna"))):
        if not os.path.isdir(kat):
            continue
        zle = [n for n, h in sorted(lock.items()) if not os.path.exists(os.path.join(kat, n)) or sha(os.path.join(kat, n)) != h]
        chk(not zle, f"label lock {wh}: {len(lock) - len(zle)}/{len(lock)} tables match" + (f"; differ/missing: {zle}" if zle else ""))
    if os.path.isdir(INPUTS):
        extra = sorted(set(os.listdir(INPUTS)) - set(lock))
        chk(not extra, "inputs/ has no unlocked tables" + (f"; unlocked: {extra}" if extra else ""))
    # interaction graphs (DP 4.2): deterministic from the raw dumps
    grafy = exp.get("graphs_sha256", {})
    kat_g = os.path.join(D, "azsecure", "grafy")
    if grafy and os.path.isdir(kat_g):
        zle = [n for n, h in sorted(grafy.items()) if not os.path.exists(os.path.join(kat_g, n)) or sha(os.path.join(kat_g, n)) != h]
        chk(not zle, f"reply/quote graphs: {len(grafy) - len(zle)}/{len(grafy)} sha256 match" + (f"; differ: {zle}" if zle else ""))
    db = os.path.join(D, "azsecure", "azsecure.sqlite")
    if os.path.exists(db):
        con = sqlite3.connect(db)
        n = con.execute("SELECT COUNT(*) FROM posty").fetchone()[0]
        f = con.execute("SELECT COUNT(DISTINCT forum) FROM posty").fetchone()[0]
        chk(n == exp["posts"] and f == exp["forums"], f"AZSecure corpus: {n} posts in {f} forums "
            f"(expected {exp['posts']} / {exp['forums']})")
    rep = os.path.join(D, "conti", "conti_struktura.txt")
    if os.path.exists(rep):
        t = open(rep, encoding="utf-8").read()
        stages = re.findall(r"praca\s+\d+\s+odbudowa\s+\d+\s+(TAK|NIE)", t)
        table_no = re.findall(r"^(\w+)\s+[\d.]+\s+[\d.]+\s+NIE$", t, re.M)
        chk(stages and all(x == "TAK" for x in stages), f"Conti graph rebuilt from logs: {stages.count('TAK')}/{len(stages)} stages match the paper")
        chk(table_no == ["diameter"], f"Conti graph vs paper Table 1: mismatches {table_no} (only 'diameter' expected: weighted vs unweighted)")
    for key, path, hard in (("seeds_sha256", os.path.join(D, "ziarna", "ziarna_v0.csv"), False),
                            ("conti_edges_sha256", os.path.join(D, "conti", "conti_krawedzie.csv"), True),
                            ("e6_rutor_sha256", os.path.join(D, "conti", "e6_rutor.csv"), False),
                            ("e6_antichat_sha256", os.path.join(D, "conti", "e6_antichat.csv"), False)) + tuple(
                            (f"e6_{fo}_{wa}_sha256", os.path.join(D, "conti", f"e6_{fo}_{wa}.csv"), False)
                            for fo in ("rutor", "antichat") for wa in ("aktywnosc", "rola")) + tuple(
                            (f"e6_szum_{fo}_{od}_sha256", os.path.join(D, "conti", f"e6_szum_{fo}_{od}.csv"), False)
                            for fo in ("rutor", "antichat") for od in ("los", "aktywnosc")) + tuple(
                            (f"e6p_{fo}_{od}_sha256", os.path.join(D, "conti", f"e6p_{fo}_{od}.csv"), False)
                            for fo in ("rutor", "antichat") for od in ("los", "aktywnosc")) + tuple(
                            (f"{n}_sha256", os.path.join(D, "conti", f"{n}.csv"), False)
                            for n in ("e6p_kalibracja_rutor", "e6p_kalibracja_slaba_rutor", "e6_rutor_ab", "e6_antichat_ab")) + (
                            ("l1_candidates_sha256", os.path.join(D, "azsecure", "l1_kandydaci.csv"), False),
                            ("ofac_cyber_contacts_sha256", os.path.join(D, "ofac", "ofac_cyber_kontakty.csv"), False),
                            ("a64_contacts_sha256", os.path.join(D, "azsecure", "a64_kontakty.csv"), False),
                            ("a7_quotes_sha256", os.path.join(D, "azsecure", "a7_cytaty.csv"), True)):
        if os.path.exists(path) and not exp.get(key):  # lesson: a silently skipped check is not a check
            chk(False, f"{os.path.relpath(path, D)} exists but derived.json has no '{key}'", False)
            continue
        if exp.get(key) and os.path.exists(path):
            same = sha(path) == exp[key]
            chk(same, f"{os.path.relpath(path, D)} sha256 {'matches' if same else 'differs'}"
                + ("" if hard or same else " (allowed: DOJ API / OFAC list content changes over time; other library "
                                            "versions)"), hard)
    for wariant, n_exp in sorted(exp.get("e2b_units_azsecure", {}).items()):
        man = os.path.join(D, f"podzialy_azsecure_{wariant}", "manifest.json")
        if os.path.exists(man):
            n = len(json.load(open(man, encoding="utf-8"))["jednostki"])
            chk(n == n_exp, f"E2b units on AZSecure ({wariant}): {n} (expected {n_exp})", False)
    print(f"\nverify: {bad} failure(s), {warn} warning(s)")
    return bad == 0


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--data-dir", default="dane")
    ap.add_argument("--steps", default="test,download,build,analyze,verify")
    ap.add_argument("--only", help="run a single named step (see --dry-run for names)")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--jobs", type=int, default=1, help="run independent steps (batches) in parallel, N processes")
    a = ap.parse_args()
    sys.stdout.reconfigure(line_buffering=True)  # step headers appear in order when output goes to a log file
    D, grupy = a.data_dir, a.steps.split(",")
    req = {l.split("==")[0]: l.split("==")[1].strip() for l in open(os.path.join(HERE, "..", "requirements.txt"))
           if "==" in l} if os.path.exists(os.path.join(HERE, "..", "requirements.txt")) else {}
    for mod, ver in req.items():
        try:
            v = __import__({"scikit-learn": "sklearn"}.get(mod, mod)).__version__
            print(f"{'OK  ' if v == ver else 'WARN'} {mod} {v} (tested: {ver})")
        except ImportError:
            print(f"MISSING {mod} (pip install -r requirements.txt)")
    print(f"python {sys.version.split()[0]} (tested: 3.12.7)\n")
    def rel(x):  # no absolute paths (user names) in the output; other drive (e.g. encrypted volume) stays absolute
        try:
            return os.path.relpath(x) if os.path.isabs(x) else x
        except ValueError:
            return x
    def przygotuj(grp, name, cmd, needs, out):
        """Print the step; return the full command, or None when it is skipped (missing input) or a dry run."""
        shown = [f"<NICK@forum list from {os.path.basename(x[1])}>" if isinstance(x, tuple) else rel(x) for x in cmd]
        print(f"[{grp}/{name}] python -I -X utf8 " + " ".join(f'"{x}"' if " " in x else x for x in shown)
              + (f" > {out}" if out else ""))
        brak = [p for p in needs if not os.path.exists(p)]
        if brak:
            print(f"   SKIPPED - missing input: {', '.join(rel(p) for p in brak)} (see the messages above / docs/reproduction.md)")
            return None
        if a.dry_run:
            return None
        lines = lambda p: [x.rstrip("\r\n") for x in open(p, encoding="utf-8") if x.strip()]
        full = [sys.executable, "-I", "-X", "utf8"]
        for x in cmd:
            full += lines(x[1]) if isinstance(x, tuple) else [x]
        return full

    def rownolegle(partia):
        """Run independent steps with at most --jobs processes; the output of each goes to <data>/logs/<step>.log
        (or to its `out` file). After all have finished, stop if any failed."""
        logi = os.path.join(D, "logs")
        os.makedirs(logi, exist_ok=True)
        kolejka = [(k, przygotuj(*k[:5])) for k in partia]
        kolejka = [(k, full) for k, full in kolejka if full]
        biegnace, zle = [], []
        while kolejka or biegnace:
            while kolejka and len(biegnace) < a.jobs:
                (grp, name, cmd, needs, out, _), full = kolejka.pop(0)
                f = open(out or os.path.join(logi, f"{name}.log"), "w", encoding="utf-8")
                biegnace.append((name, subprocess.Popen(full, stdout=f, stderr=subprocess.STDOUT if not out else None),
                                 f, time.time()))
            time.sleep(1)
            for b in list(biegnace):
                name, p, f, t0 = b
                if p.poll() is not None:
                    f.close()
                    biegnace.remove(b)
                    print(f"   done [{name}] exit {p.returncode}, {time.time() - t0:.0f} s"
                          + ("" if p.returncode == 0 else f" — see {rel(f.name)}"))
                    if p.returncode != 0:
                        zle.append(name)
        if zle:
            sys.exit(f"steps failed: {', '.join(zle)}")

    kroki = [k for k in plan(D) if (k[1] == a.only if a.only else k[0] in grupy)]
    i = 0
    while i < len(kroki):
        grp, name, cmd, needs, out, batch = kroki[i]
        if cmd == "copy_inputs":
            print(f"[{grp}/{name}] copy inputs/ -> {rel(os.path.join(D, 'ziarna'))}")
            if not a.dry_run and copy_inputs(D) != 0:
                sys.exit("step inputs failed: a file in the data directory differs from inputs/ (see WARN above)")
            i += 1
            continue
        if batch and a.jobs > 1:
            n = 1
            while i + n < len(kroki) and kroki[i + n][5] == batch:
                n += 1
            print(f"== batch '{batch}': {n} independent steps, up to {a.jobs} in parallel")
            rownolegle(kroki[i:i + n])
            i += n
            continue
        full = przygotuj(grp, name, cmd, needs, out)
        i += 1
        if not full:
            continue
        t0 = time.time()
        if out:
            with open(out, "w", encoding="utf-8") as f:
                r = subprocess.run(full, stdout=f)
        else:
            r = subprocess.run(full)
        print(f"   done [{name}] {time.time() - t0:.0f} s")
        if r.returncode != 0:
            sys.exit(f"step {name} failed (exit {r.returncode})")
    if "verify" in grupy and not a.only:
        print("\n== verify")
        sys.exit(0 if a.dry_run or verify(D) else 1)


if __name__ == "__main__":
    main()
