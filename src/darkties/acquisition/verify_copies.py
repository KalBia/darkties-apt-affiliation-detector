"""Verify a copy of the data directory (e.g. after moving it into the encrypted container): sha256 of every file +
agreement with the manifests.

Usage:
    python -I -X utf8 -m darkties.acquisition.verify_copies data data_copy
(first argument: source directory, second: copy directory, e.g. in the mounted container)

Exit code 0 = everything matches; 1 = differences (printed).
Manifests: azsecure/MANIFEST.csv (columns dataset, file, sha256 -> raw/<dataset>/<file>),
           doj_indictments/MANIFEST.csv (columns case, file, sha256 -> <case>/<file>).
"""
import csv, hashlib, os, sys


def sha(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def tree(root):
    out = {}
    for d, _, files in os.walk(root):
        for n in files:
            p = os.path.join(d, n)
            out[os.path.relpath(p, root).replace("\\", "/")] = p
    return out


src, dst = sys.argv[1], sys.argv[2]
A, B = tree(src), tree(dst)
errors = []
for k in sorted(set(A) - set(B)):
    errors.append(f"missing in the copy: {k}")
for k in sorted(set(B) - set(A)):
    errors.append(f"extra in the copy: {k}")
same = 0
for k in sorted(set(A) & set(B)):
    if sha(A[k]) != sha(B[k]):
        errors.append(f"different content: {k}")
    else:
        same += 1
print(f"files: source {len(A)}, copy {len(B)}, identical {same}")

for man, key, path in (("azsecure/MANIFEST.csv", "dataset", "azsecure/raw/{}/{}"),
                       ("doj_indictments/MANIFEST.csv", "case", "doj_indictments/{}/{}")):
    mp = os.path.join(dst, man)
    if not os.path.exists(mp):
        errors.append(f"no manifest in the copy: {man}")
        continue
    n = 0
    for r in csv.DictReader(open(mp, encoding="utf-8")):
        p = os.path.join(dst, path.format(r[key], r["file"]))
        if not os.path.exists(p):
            errors.append(f"{man}: missing file {p}")
        elif sha(p) != r["sha256"]:
            errors.append(f"{man}: sha256 mismatch {p}")
        else:
            n += 1
    print(f"{man}: matching the manifest {n}")

if errors:
    print("DIFFERENCES:")
    print("\n".join(errors))
    sys.exit(1)
print("ALL MATCH")
