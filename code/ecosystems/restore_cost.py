"""Size of a module at removal and size of the change that brought it back.

Same presence rule as uniform_screen.py (first-parent A/D, netted per commit), but it keeps
the first-parent commit of each return. For every exit in data/ecosystems/notice/notice-signal.csv
(non-modules and one-day moves already dropped) it records, from diffs restricted to the
module's own files:
  removed_files, removed_lines   files and lines deleted for the key at the exit commit
  restored_files, restored_lines files and lines added for the key at the return commit
  changed_vs_removed            lines added plus deleted between the last version before
                                removal and the version at the return commit (0 = verbatim)
  age_days                      first entry of the key to the exit
  commits_prior_year            commits touching the key's files in the 365 days before the exit
Usage: restore_cost.py <out.csv> <name=repo|ref|regex>...   (run from the repo root)
"""
import collections, csv, datetime as dt, os, re, subprocess, sys
from multiprocessing import Pool

SPECS = {a.split("=", 1)[0]: a.split("=", 1)[1].split("|", 2) for a in sys.argv[2:]}
SPECS["camel"] = ["./clones/apache_camel.git", "main", r"^components/(?:[^/]+/)*?(camel-[^/]+)/src/main/"]
D = dt.date.fromisoformat

def git(repo, *a): return subprocess.run(["git", "-C", repo] + list(a), capture_output=True, text=True, errors="replace").stdout

def keyof(pat, p):
    m = pat.match(p)
    return next(g for g in m.groups() if g).lower().replace("-", "_") if m else None

def numstat(repo, a, b, pat, keys, pathspec):
    """{key: [files, added, deleted]} for paths of the given keys between a and b, limited to pathspec."""
    out = collections.defaultdict(lambda: [0, 0, 0])
    for line in git(repo, "diff", "--no-renames", "--numstat", a, b, "--", *pathspec).splitlines():
        x = line.split("\t")
        if len(x) != 3: continue
        k = keyof(pat, x[2])
        if k in keys:
            o = out[k]; o[0] += 1
            o[1] += int(x[0]) if x[0].isdigit() else 0; o[2] += int(x[1]) if x[1].isdigit() else 0
    return out

def work(eco):
    repo, ref, rx = SPECS[eco]; pat = re.compile(rx)
    log = git(repo, "log", ref, "--first-parent", "--diff-merges=first-parent", "--no-renames", "--diff-filter=AD",
              "--name-status", "--reverse", "--format=C\t%H\t%cI")
    cnt = collections.Counter(); entry = {}; ev = collections.defaultdict(list); paths = collections.defaultdict(set); cur = None
    commits = []
    for line in log.splitlines():
        if line.startswith("C\t"):
            _, h, d = line.split("\t"); cur = [h, d[:10], []]; commits.append(cur); continue
        if not line.strip() or cur is None: continue
        st, p = line.split("\t", 1); k = keyof(pat, p)
        if k: cur[2].append((st[0], k)); paths[k].add(p)
    for h, d, ch in commits:
        born, died = set(), set()
        for st, k in ch:
            b = cnt[k] > 0; cnt[k] += 1 if st == "A" else -1; a = cnt[k] > 0
            if a and not b: born.add(k)
            if b and not a: died.add(k)
        for k in died - born: ev[k].append(("D", h, d))
        for k in born - died:
            entry.setdefault(k, d); ev[k].append(("A", h, d))
    rows = [r for r in csv.DictReader(open("data/ecosystems/notice/notice-signal.csv")) if r["ecosystem"] == eco]
    def ns(a, b, k):
        return numstat(repo, a, b, pat, {k}, sorted(paths[k]))
    keys_all = {r["module"] for r in rows}
    out = []
    for r in rows:
        k = r["module"]; dex = None; dret = None
        for i, (t, h, d) in enumerate(ev[k]):
            if t == "D" and d == r["exit_date"]:
                dex = h
                nxt = [x for x in ev[k][i + 1:] if x[0] == "A"]
                if nxt and r["return_date"]: dret = nxt[0][1]
                break
        o = {"ecosystem": eco, "module": k, "exit_date": r["exit_date"], "return_date": r["return_date"],
             "same_commit_exits": r["same_commit_exits"], "exit_commit_fp": (dex or "")[:12], "return_commit_fp": (dret or "")[:12],
             "age_days": (D(r["exit_date"]) - D(entry[k])).days if k in entry else "",
             "removed_files": "", "removed_lines": "", "restored_files": "", "restored_lines": "", "changed_vs_removed": "",
             "commits_prior_year": ""}
        if dex:
            s = ns(dex + "^1", dex, k).get(k)
            if s: o["removed_files"], o["removed_lines"] = s[0], s[2]
            since = (D(r["exit_date"]) - dt.timedelta(days=365)).isoformat()
            o["commits_prior_year"] = len(git(repo, "log", "--format=%h", f"--since={since}", f"--until={r['exit_date']}",
                                              dex + "^1", "--", *sorted(paths[k])).split())
        if dret:
            s = ns(dret + "^1", dret, k).get(k)
            if s: o["restored_files"], o["restored_lines"] = s[0], s[1]
            c = ns(dex + "^1", dret, k).get(k)
            o["changed_vs_removed"] = (c[1] + c[2]) if c else 0
        out.append(o)
    print(eco, len(out), flush=True)
    return out

if __name__ == "__main__":
    ecos = sorted({r["ecosystem"] for r in csv.DictReader(open("data/ecosystems/notice/notice-signal.csv"))})
    with Pool(os.cpu_count() or 1) as p:
        res = p.map(work, ecos)
    rows = [r for x in res for r in x]
    with open(sys.argv[1], "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0])); w.writeheader(); w.writerows(rows)
