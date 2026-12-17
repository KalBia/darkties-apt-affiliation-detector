"""The ordered list of reproduction steps.

A step is a tuple (group, name, command, required inputs, stdout file, batch):
    group     test | download | build | analyze (selected with --steps)
    command   list of arguments after `python -I -X utf8`; ("-m", module) runs a module, ("@lines", path) expands to the
              non-empty lines of a file when the step runs; the string "copy_inputs" is the internal step "inputs"
    required  paths that must exist, otherwise the step is skipped with a message
    stdout    file that receives the step's standard output (None: the driver's output or the step log)
    batch     consecutive steps with the same batch name are independent of each other and may run in parallel
              (--jobs N); every script seeds its own random generator, so the order does not change any result
"""

import os

from darkties.reproduce.config import EXP, INPUTS, TESTS


def m(module):
    """Step that runs a module of the package: ("-m", "darkties.<module>")."""
    return ("-m", f"darkties.{module}")


def pytest_step(name, *extra):
    """Step that runs one test file from tests/ with pytest (no cache directory is written)."""
    return [("-m", "pytest"), "-q", "-p", "no:cacheprovider", os.path.join(TESTS, name), *extra]


def protocol_args(p):
    """Trailing arguments of darkties.experiments.e6.protocol from a [e6.protocol] table of the configuration."""
    return [p["reps"], p["mapping"], p["visibility"], p["scenarios"], p["nperm"], p["full_perm"]]


def copy_inputs(D):
    """Step "inputs": copy hand-made inputs from the repository into <data>/seeds/ (never overwrite)."""
    if not os.path.isdir(INPUTS):
        print(f"   no {os.path.normpath(INPUTS)} directory - nothing to copy")
        return 0
    target = os.path.join(D, "seeds")
    os.makedirs(target, exist_ok=True)
    differ = 0
    for n in sorted(os.listdir(INPUTS)):
        src, dst = os.path.join(INPUTS, n), os.path.join(target, n)
        data = open(src, "rb").read()
        if not os.path.exists(dst):
            open(dst, "wb").write(data)
            print(f"   copied {n}")
        elif open(dst, "rb").read() == data:
            print(f"   {n}: already present, identical")
        else:
            differ += 1
            print(f"   WARN {n}: already present and DIFFERENT from inputs/ - not overwritten")
    return 0 if differ == 0 else 1


class Paths:
    """Files of the data directory D that more than one step reads."""

    def __init__(self, D):
        self.D = D
        self.db = self.j("azsecure", "azsecure.sqlite")
        self.seeds = self.j("seeds", "seeds_v0.csv")
        self.roles = self.j("seeds", "conti_roles_doj.txt")
        self.groups = self.j("seeds", "labels_groups.csv")
        self.aliases = self.j("seeds", "labels_aliases.csv")
        self.labels = [self.groups, self.j("seeds", "labels_actors.csv"), self.aliases]
        self.constraints = self.j("seeds", "l1_constraints.csv")
        self.matches = self.j("seeds", "persona_matches.csv")
        self.seed_matches = self.j("azsecure", "seed_matches.csv")
        self.edges = self.j("conti", "conti_edges.csv")

    def j(self, *p):
        return os.path.join(self.D, *p)

    def graph(self, forum, variant="b"):
        """Reply graph of a forum: variant b (replies) or ab (replies and quotes)."""
        return self.j("azsecure", "graphs", f"{forum}_eve_{variant}.csv")


def plan(D, cfg):
    """Every step in order (tuples described in the module docstring); cfg = configs/reproduce.toml."""
    P = Paths(D)
    st = []

    def add(grp, name, cmd, needs=(), out=None, batch=None):
        st.append((grp, name, cmd, list(needs), out, batch))

    unit_tests(add)
    downloads(add, P)
    builds(add, P)
    label_analyses(add, P)
    graph_analyses(add, P)
    runs = simulation_runs(add, P, cfg)
    run_summaries(add, P, cfg, runs)
    e2b_units(add, P, cfg)
    return st


def unit_tests(add):
    """test (no data needed): unit tests of the evaluation tools on synthetic data with known answers."""
    for name, file in (
        ("tests_common", "test_common.py"),
        ("tests_ranking_interface", "test_ranking.py"),
        ("tests_cli", "test_cli.py"),
        ("tests_reproduce_config", "test_reproduce_config.py"),
        ("tests_ranking_metrics", "test_metrics.py"),
        ("tests_folds_runner", "test_folds_runner.py"),
        ("tests_quotes", "test_quote_graph.py"),
        ("tests_l1_linking", "test_account_linking.py"),
        ("tests_contact_fields", "test_profile_contacts.py"),
        ("tests_contact_search", "test_contact_search.py"),
        ("tests_graph_windows", "test_time_windows.py"),
        ("tests_doj_press_releases", "test_doj_press_releases.py"),
        ("tests_forum_mentions", "test_forum_mentions.py"),
        ("tests_ofac_pseudonyms", "test_ofac_pseudonyms.py"),
        ("tests_expected", "test_expected.py"),
        ("tests_dates", "test_dates.py"),
        ("tests_verify_copies", "test_verify_copies.py"),
        ("tests_seeds_validation", "test_seeds.py"),
        ("tests_conti_graph", "test_conti_graph.py"),
    ):
        add("test", name, pytest_step(file), batch="tests")


def downloads(add, P):
    """download: raw data; DOJ and OFAC are live sources and change over time."""
    j = P.j
    add("download", "doj_sweep", [m("acquisition.doj_press_releases"), j("doj_2026-11-17")])
    # further title words for the full-text search of forum names (part 3 §11); live API, changes over time
    add("download", "doj_extended", [m("acquisition.doj_press_releases_extended"), j("doj_extended")])
    add("download", "azsecure", [m("acquisition.azsecure"), j("azsecure")])
    add("download", "conti", [m("acquisition.conti"), j("conti")])
    add(
        "download",
        "doj_indictments",
        [m("acquisition.doj_indictments"), os.path.join(EXP, "doj_indictments.csv"), j("doj_indictments")],
    )
    add("download", "ofac", [m("acquisition.ofac"), j("ofac")])  # live list: changes over time (verify warns)


def builds(add, P):
    """build: corpus database, dates, hand-made inputs, seed list, Conti graph and nick list."""
    j = P.j
    add("build", "sqlite", [m("corpus.azsecure_sqlite"), j("azsecure")])
    add("build", "dates", [m("corpus.dates"), P.db])
    add("build", "inputs", "copy_inputs")  # internal step: inputs/ -> <data>/seeds/
    add(
        "build",
        "seeds",
        [m("labels.seeds"), j("doj_2026-11-17", "doj_candidates.json"), j("seeds"), P.seeds],
        P.labels,
    )
    add("build", "conti_graph", [m("graphs.conti_graph"), j("conti", "raw"), P.seeds, j("conti")], [P.seeds])
    add("build", "conti_nicks", [m("labels.conti_nicks"), j("conti", "raw"), j("conti", "conti_nicks.csv")])


def label_analyses(add, P):
    """analyze, labels: seed matching, L1 account linking, contact identifiers, OFAC pseudonyms, DOJ forum names."""
    j = P.j
    # exact and normalised match of seed aliases to forum authors (part 1 §3)
    add("analyze", "seed_matching", [m("labels.seed_matching"), P.seeds, P.db, P.seed_matches], [P.seeds])
    # L1 account linking (transliteration, homoglyphs, leet, edit distance 1, profile slugs) with rarity of the nick
    # (Perito et al. 2011) and the time-impossibility filter; regression against the seed matching pair by pair
    # (part 3 §1)
    add(
        "analyze",
        "l1_linking",
        [
            m("labels.account_linking"),
            "--seeds",
            P.seeds,
            "--db",
            P.db,
            "--out",
            j("azsecure", "l1_candidates.csv"),
            "--constraints",
            P.constraints,
            "--seed-matches",
            P.seed_matches,
        ],
        [P.seeds, P.constraints, P.seed_matches],
    )
    # known contact identifiers (DanaBot complaint by hand; e-mails of OFAC CYBER entries) in profile fields and posts
    # (part 3 §4)
    contacts_m = j("seeds", "manual_contacts.csv")
    contacts_o = j("ofac", "ofac_cyber_contacts.csv")
    add(
        "analyze", "contact_fields", [m("labels.profile_contacts"), j("azsecure"), j("azsecure", "author_contacts.csv")]
    )
    add(
        "analyze",
        "ofac_contacts",
        [m("labels.ofac_contacts"), j("ofac", "raw"), P.aliases, contacts_o],
        [j("ofac", "raw", "SDN.CSV"), P.aliases],
    )
    add(
        "analyze",
        "contact_search",
        [
            m("labels.contact_search"),
            "--azsecure",
            j("azsecure"),
            "--db",
            P.db,
            "--contacts",
            contacts_m,
            contacts_o,
            "--out",
            j("azsecure", "contact_matches.csv"),
        ],
        [contacts_m, contacts_o],
    )
    # pseudonyms of persons on the OFAC list (CYBER programs) that are not yet seeds, and L1 linking of them to the
    # AZSecure accounts (part 3 §11); the OFAC list is live, so the counts can change over time
    ofac_new = j("ofac", "ofac_new_pseudonyms.csv")
    add(
        "analyze",
        "ofac_pseudonyms",
        [m("labels.ofac_pseudonyms"), j("ofac", "raw"), P.seeds, ofac_new],
        [j("ofac", "raw", "SDN.CSV"), P.seeds],
    )
    add(
        "analyze",
        "l1_linking_ofac",
        [
            m("labels.account_linking"),
            "--seeds",
            ofac_new,
            "--db",
            P.db,
            "--out",
            j("azsecure", "l1_candidates_ofac.csv"),
            "--constraints",
            P.constraints,
        ],
        [ofac_new, P.constraints],
    )
    # names of the AZSecure forums in the full text of both pools of DOJ press releases (part 3 §11)
    doj_pools = [j("doj_2026-11-17", "doj_raw.json"), j("doj_extended", "doj_raw.json")]
    add(
        "analyze",
        "forum_mentions",
        [m("labels.forum_mentions"), "--releases", *doj_pools, "--out", j("doj_extended", "forum_mentions.json")],
        doj_pools,
        out=j("doj_extended", "forum_mentions.txt"),
    )
    # metadata profile of the candidates for the review by hand (part 1 §3);
    # ("@lines", path) = NICK@forum list read when the step runs
    add(
        "analyze",
        "candidate_metadata",
        [
            m("labels.candidate_metadata"),
            P.db,
            j("azsecure", "candidate_metadata.txt"),
            ("@lines", j("seeds", "candidates_metadata_review.txt")),
        ],
        [j("seeds", "candidates_metadata_review.txt")],
    )


def graph_analyses(add, P):
    """analyze, graphs: thread profile, reply and quote graphs, impact of quotes, time-window regression."""
    j = P.j
    # thread-structure profile and reply graphs, variant (b) (part 1 §4)
    add("analyze", "thread_profile", [m("graphs.thread_profile"), P.db, j("azsecure", "thread_profile.txt")])
    add(
        "analyze",
        "reply_graphs",
        [
            m("graphs.reply_graph"),
            P.db,
            j("azsecure", "graphs"),
            j("azsecure", "reply_graph_report.txt"),
            ("@lines", j("seeds", "candidates_reply_graph.txt")),
        ],
        [j("seeds", "candidates_reply_graph.txt")],
    )
    # variant (a) of the reply graph (V quotes a post of W) from the HTML column of the raw dumps + union (a)+(b)
    # (part 3 §5)
    add(
        "analyze",
        "quote_structure",
        [m("graphs.quote_structure"), j("azsecure"), j("azsecure", "quote_structure.txt")],
    )
    add("analyze", "quote_graph", [m("graphs.quote_graph"), j("azsecure")])
    add(
        "analyze",
        "quote_impact",
        [m("experiments.quote_impact"), P.db, j("azsecure", "graphs"), P.matches, j("azsecure", "quote_impact.txt")],
        [P.matches],
    )
    # time-windowed graphs (for E3/E5): without a window the tool must reproduce every full graph byte for byte
    add(
        "analyze",
        "graph_windows_regression",
        pytest_step("test_time_windows.py", "-k", "on_data", "--azsecure-dir", j("azsecure")),
    )


def simulation_runs(add, P, cfg):
    """Heavy simulation runs, independent of each other (inputs: graphs, Conti edges, seeds): batch "runs".
    Returns their output files by kind, for the summaries."""
    j, e6 = P.j, cfg["e6"]
    forums_e6, mappings = e6["forums"], e6["mappings"]
    inject = [P.edges, P.seeds, P.roles]
    runs = {"synthetic": [], "variants": [], "noise": [], "protocol": []}
    for run in cfg["synthetic_injection"]:  # semi-synthetic injection of a regular group (part 1 §5)
        name, out = run["name"], j("azsecure", run["name"] + ".csv")
        runs["synthetic"].append((name, out))
        add(
            "analyze",
            name,
            [m("experiments.synthetic_injection"), P.graph(run["forum"]), out] + run["args"],
            batch="runs",
        )
    for forum in forums_e6:  # E6 base runs (part 1 §6)
        add(
            "analyze",
            f"e6_{forum}",
            [m("experiments.e6.injection"), P.graph(forum), *inject, j("conti", f"e6_{forum}.csv")],
            [P.seeds, P.roles],
            batch="runs",
        )
        # the same E6 with the denser host graph (a)+(b) — cost of the additional quote ties (part 3 §5)
        add(
            "analyze",
            f"e6_{forum}_ab",
            [m("experiments.e6.injection"), P.graph(forum, "ab"), *inject, j("conti", f"e6_{forum}_ab.csv")],
            [P.seeds, P.roles],
            batch="runs",
        )
    # E6 robustness variants (part 2 §3): activity-matched mapping and position-dependent visibility
    for forum in forums_e6:
        for variant, extra in e6["variants"].items():
            out = j("conti", f"e6_{forum}_{variant}.csv")
            runs["variants"].append(out)
            add(
                "analyze",
                f"e6_{forum}_{variant}",
                [m("experiments.e6.injection"), P.graph(forum), *inject, out] + extra,
                [P.seeds, P.roles],
                batch="runs",
            )
    # E6 part 2 (label noise) on the input side: a fraction of seeds are wrong labels (part 2 §4)
    for forum in forums_e6:
        for mapping in mappings:
            out = j("conti", f"e6_noise_{forum}_{mapping}.csv")
            runs["noise"].append(out)
            add(
                "analyze",
                f"e6_noise_{forum}_{mapping}",
                [m("experiments.e6.seed_noise"), P.graph(forum), *inject, out, e6["seed_noise"]["reps"], mapping],
                [P.seeds, P.roles],
                batch="runs",
            )
    # E6 through the evaluation protocol (fold generator + runner; leave-one-actor-out on labelled Conti members)
    pr = e6["protocol"]
    protocol = [m("experiments.e6.protocol")]
    for forum in forums_e6:
        for mapping in mappings:
            out = j("conti", f"e6p_{forum}_{mapping}.csv")
            runs["protocol"].append(out)
            add(
                "analyze",
                f"e6p_{forum}_{mapping}",
                protocol
                + [P.graph(forum), forum, P.edges, P.seeds, P.groups, out]
                + protocol_args({**pr, "mapping": mapping}),
                [P.seeds],
                batch="runs",
            )
    # calibration of the conditional against the full permutation test (strong and weak signal)
    for cal in pr["calibration"]:
        out = j("conti", cal["out"] + ".csv")
        add(
            "analyze",
            cal["name"],
            protocol + [P.graph(cal["forum"]), cal["forum"], P.edges, P.seeds, P.groups, out] + protocol_args(cal),
            [P.seeds],
            batch="runs",
        )
    return runs


def run_summaries(add, P, cfg, runs):
    """Summaries and analyses of the simulation runs (fast)."""
    j, forums_e6 = P.j, cfg["e6"]["forums"]
    for name, out in runs["synthetic"]:
        add(
            "analyze",
            name + "_summary",
            [m("experiments.synthetic_injection_summary"), out],
            out=j("azsecure", name + "_summary.txt"),
        )
    for forum in forums_e6:
        for suf in ("", "_ab"):
            add(
                "analyze",
                f"e6_{forum}{suf}_summary",
                [m("experiments.e6.summary"), j("conti", f"e6_{forum}{suf}.csv")],
                out=j("conti", f"e6_{forum}{suf}_summary.txt"),
            )
    add(
        "analyze",
        "e6_ab_comparison",
        [m("experiments.e6.quote_host_comparison")]
        + [
            x
            for fo in forums_e6
            for x in (fo, j("conti", f"e6_{fo}_summary.txt"), j("conti", f"e6_{fo}_ab_summary.txt"))
        ],
        out=j("conti", "e6_ab_comparison.txt"),
    )
    base = [j("conti", "e6_rutor.csv"), j("conti", "e6_antichat.csv")]
    add(
        "analyze",
        "e6_analysis",
        [m("experiments.e6.analysis"), j("conti", "e6_analysis.txt"), *base, "--conti", P.edges],
    )
    add(
        "analyze",
        "e6_robustness",
        [m("experiments.e6.robustness"), j("conti", "e6_robustness.txt"), "--base", *base, "--variants"]
        + runs["variants"],
    )
    add(
        "analyze",
        "e6_seed_noise",
        [m("experiments.e6.seed_noise_analysis"), j("conti", "e6_noise_analysis.txt")] + runs["noise"],
    )
    add(
        "analyze",
        "e6p_summary",
        [m("experiments.e6.protocol_summary"), j("conti", "e6p_summary.txt")] + runs["protocol"],
    )


def e2b_units(add, P, cfg):
    """E2b dry run on AZSecure: how many evaluation units (group x forum with >= 2 labelled actors) exist under each
    label setting; the later variants (December report §3) use the group categories of decision 7, the unit "class"
    and the reply graphs of all 10 forums as population."""
    e2b = cfg["e2b"]
    for unit in e2b["units"]:
        name = unit["name"]
        add(
            "analyze",
            f"e2b_units_{name}",
            [m("evaluation.folds"), "--labels", P.seeds, "--groups", P.groups, "--matches", P.matches]
            + [x for fo in e2b["forums"][unit["forums"]] for x in ("--population-graph", f"{fo}={P.graph(fo)}")]
            + ["--out", P.j(f"folds_azsecure_{name}")]
            + unit["args"],
            [P.seeds, P.matches],
        )
