"""Write expected/derived.json: the label lock and the published checksums and key numbers that `verify` checks.

Two uses:
    uv run darkties expected --labels-only
        re-lock the hand-made inputs after a label change: labels_lock_sha256 = SHA-256 of every file in inputs/
        (protocol §3 point 5: in the same commit as the change, with the reason in the commit message); all other
        values are kept. Copy the changed inputs into <data>/seeds/ as well — `reproduce` never overwrites them.
    uv run darkties expected --data-dir data
        after a from-scratch run of `reproduce` (published results change only then): corpus counts, the derived
        files that verify checks (the list of darkties.reproduce.checks.derived_files), the 34 graphs, the E2b unit
        counts of the fold manifests, and the label lock. A file missing in the data directory stops the run (nothing is
        written), unless --keep-missing keeps its current value.

--dry-run prints what would change and writes nothing. The raw-file manifests expected/{azsecure,conti,
doj_indictments,ofac}.csv are not touched (they change only with a new download of the sources).
"""

import argparse
import json
import os
import sqlite3
import sys

from darkties.common.io import sha256_file
from darkties.reproduce.checks import derived_files
from darkties.reproduce.config import CONFIG, EXP, INPUTS, load_config

DERIVED = os.path.join(EXP, "derived.json")


def label_lock(inputs=None):
    """SHA-256 of every file in inputs/ (default: the repository's), by name."""
    inputs = inputs or INPUTS
    return {n: sha256_file(os.path.join(inputs, n)) for n in sorted(os.listdir(inputs))}


def from_data(D, cfg, current, keep_missing):
    """All values of derived.json computed from the data directory D; returns (values, missing paths)."""
    d, missing = {}, []

    def value(key, path, compute):
        if os.path.exists(path):
            d[key] = compute(path)
        else:
            missing.append(path)
            if keep_missing and key in current:
                d[key] = current[key]

    db = os.path.join(D, "azsecure", "azsecure.sqlite")
    if os.path.exists(db):
        con = sqlite3.connect(db)
        try:
            d["posts"] = con.execute("SELECT COUNT(*) FROM posts").fetchone()[0]
            d["forums"] = con.execute("SELECT COUNT(DISTINCT forum) FROM posts").fetchone()[0]
        finally:
            con.close()
    else:
        missing.append(db)
        if keep_missing:
            d.update({k: current[k] for k in ("posts", "forums") if k in current})
    for key, rel, _hard in derived_files(cfg):
        value(key, os.path.join(D, *rel), sha256_file)
    d["labels_lock_sha256"] = label_lock()
    gdir = os.path.join(D, "azsecure", "graphs")
    if os.path.isdir(gdir):
        names = sorted(n for n in os.listdir(gdir) if n.endswith(".csv"))
        d["graphs_sha256"] = {n: sha256_file(os.path.join(gdir, n)) for n in names}
    else:
        missing.append(gdir)
        if keep_missing:
            d["graphs_sha256"] = current.get("graphs_sha256", {})
    units = {}
    for unit in cfg["e2b"]["units"]:
        path = os.path.join(D, f"folds_azsecure_{unit['name']}", "manifest.json")
        if os.path.exists(path):
            with open(path, encoding="utf-8") as f:
                units[unit["name"]] = len(json.load(f)["units"])
        else:
            missing.append(path)
            if keep_missing and unit["name"] in current.get("e2b_units_azsecure", {}):
                units[unit["name"]] = current["e2b_units_azsecure"][unit["name"]]
    d["e2b_units_azsecure"] = units
    return d, missing


def changes(old, new, prefix=""):
    """Lines describing the differences between two derived.json dicts (values shortened)."""
    out = []
    for k in sorted(set(old) | set(new)):
        a, b = old.get(k), new.get(k)
        if isinstance(a, dict) or isinstance(b, dict):
            out += changes(a or {}, b or {}, f"{prefix}{k}.")
        elif a != b:
            short = [str(x)[:12] if isinstance(x, str) and len(x) == 64 else x for x in (a, b)]
            out.append(f"  {prefix}{k}: {short[0]} -> {short[1]}")
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    mode = ap.add_mutually_exclusive_group(required=True)
    mode.add_argument("--labels-only", action="store_true", help="re-lock inputs/ only, keep all other values")
    mode.add_argument("--data-dir", help="data directory of a from-scratch run of reproduce")
    ap.add_argument("--config", default=CONFIG, help="parameters of the steps (default: configs/reproduce.toml)")
    ap.add_argument("--keep-missing", action="store_true", help="keep the current value of a file missing in the data")
    ap.add_argument("--out", default=DERIVED, help="output (default: expected/derived.json)")
    ap.add_argument("--dry-run", action="store_true", help="print the changes, write nothing")
    a = ap.parse_args(argv)
    with open(DERIVED, encoding="utf-8") as f:
        text_now = f.read().replace("\r\n", "\n")
    current = json.loads(text_now)
    if a.labels_only:
        new = dict(current)
        new["labels_lock_sha256"] = label_lock()
    else:
        new, missing = from_data(a.data_dir, load_config(a.config), current, a.keep_missing)
        for p in missing:
            print(("kept current value, missing: " if a.keep_missing else "MISSING: ") + os.path.normpath(p))
        if missing and not a.keep_missing:
            sys.exit(
                f"{len(missing)} file(s) missing in {a.data_dir}; nothing written (use --keep-missing to keep them)"
            )
    diff = changes(current, new)
    text = json.dumps(new, indent=2, ensure_ascii=False)
    if diff:
        print("\n".join(diff))
    elif text != text_now:
        print("values unchanged; key order normalised (label lock sorted by file name)")
    else:
        print("no change")
    if a.dry_run or (a.out == DERIVED and text == text_now):
        return
    with open(a.out, "w", encoding="utf-8", newline="\n") as f:
        f.write(text)
    print(f"-> {a.out}")


if __name__ == "__main__":
    main()
