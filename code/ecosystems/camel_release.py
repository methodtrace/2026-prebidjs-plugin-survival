"""Attribute each Camel exit to the first camel-X.Y.0 release that contains its commit.

A main commit ships in the lowest-versioned X.Y.0 tag that has it as an ancestor (tags sit on
maintenance branches, so tag dates alone misplace main commits made after a branch was cut).
Usage: camel_release.py <clone> <camel-exits-raw.csv> <out.csv>
"""
import csv, os, re, subprocess, sys
from multiprocessing import Pool
repo, inp, out = sys.argv[1:4]
def rel(h):
    tags = subprocess.run(["git", "-C", repo, "tag", "--contains", h, "camel-*.0"], capture_output=True, text=True).stdout.split()
    v = sorted((tuple(map(int, m.groups())), t) for t in tags if (m := re.fullmatch(r"camel-(\d+)\.(\d+)\.0", t)))
    return h, v[0][1] if v else "unreleased"
rows = list(csv.DictReader(open(inp)))
with Pool(os.cpu_count() or 1) as p: R = dict(p.map(rel, sorted({r["exit_commit"] for r in rows})))
D = {l.split()[0]: l.split()[1] for l in subprocess.run(["git", "-C", repo, "for-each-ref", "--format=%(refname:short) %(creatordate:short)", "refs/tags/camel-*.0"], capture_output=True, text=True).stdout.splitlines()}
for r in rows:
    r["release"] = R[r["exit_commit"]]; r["release_date"] = D.get(r["release"], "")
    r["major_release"] = int(bool(re.fullmatch(r"camel-\d+\.0\.0", r["release"])))
with open(out, "w", newline="") as f:
    w = csv.DictWriter(f, fieldnames=list(rows[0])); w.writeheader(); w.writerows(rows)
