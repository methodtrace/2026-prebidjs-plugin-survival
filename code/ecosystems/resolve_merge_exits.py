"""For exits dated at a merge commit, find the side-branch commit that deleted the module.
Adds source_commit (the deleting commit, or the exit commit itself) to each exit row.
Usage: resolve_merge_exits.py <screen-exits.csv> <out.csv> <specs...>"""
import csv, re, subprocess, sys
rows = list(csv.DictReader(open(sys.argv[1])))
specs = {a.split("=", 1)[0]: a.split("=", 1)[1].split("|", 2) for a in sys.argv[3:]}
def git(repo, *a): return subprocess.run(["git", "-C", repo] + list(a), capture_output=True, text=True, errors="replace").stdout
cache = {}
for r in rows:
    repo, ref, rx = specs[r["ecosystem"]]; h = r["exit_commit"]
    if (repo, h) not in cache:
        cache[(repo, h)] = git(repo, "show", "-s", "--format=%P", h).split()
    ps = cache[(repo, h)]
    r["source_commit"] = h
    if len(ps) > 1:
        key = ("side", repo, h)
        if key not in cache:
            out = git(repo, "log", "--no-renames", "--diff-filter=D", "--name-only", "--format=C %h", f"{ps[0]}..{h}")
            m = {}; cur = None; pat = re.compile(rx)
            for line in out.splitlines():
                if line.startswith("C "): cur = line[2:]; continue
                mm = pat.match(line) if line else None
                if mm:
                    k = next(g for g in mm.groups() if g).lower().replace("-", "_")
                    m.setdefault(k, cur)  # git log is newest first: first hit is the latest deletion
            cache[key] = m
        r["source_commit"] = cache[key].get(r["module"], h)
with open(sys.argv[2], "w", newline="") as f:
    w = csv.DictWriter(f, fieldnames=list(rows[0])); w.writeheader(); w.writerows(rows)
print(sum(r["source_commit"] != r["exit_commit"] for r in rows), "exits moved to side-branch commits")
