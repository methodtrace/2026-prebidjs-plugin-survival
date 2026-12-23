"""Uniform screen for the comparison paper.

One method for every ecosystem: module keys from a path regex, presence from
first-parent A/D counts, entries, exits and returns. Writes per-exit rows with the
exit commit's subject and the module keys it added, so moves and renames can be
flagged, plus per-module entry dates. Usage:
  uniform_screen.py <outdir> <name=repo|ref|regex>...
"""
import collections, csv, os, re, subprocess, sys
from multiprocessing import Pool

def scan(spec):
    name, repo, ref, rx = spec
    pat = re.compile(rx)
    out = subprocess.run(["git", "-C", repo, "log", ref, "--first-parent", "--diff-merges=first-parent",
                          "--no-renames", "--diff-filter=AD", "--name-status", "--reverse",
                          "--format=C\t%h\t%cI\t%s"], capture_output=True, text=True, errors="replace").stdout
    head = subprocess.run(["git", "-C", repo, "log", "-1", "--format=%cI", ref], capture_output=True, text=True, errors="replace").stdout[:10]
    commits = []; cur = None
    for line in out.splitlines():
        if line.startswith("C\t"):
            _, h, d, s = (line.split("\t", 3) + [""])[:4]; cur = [h, d[:10], s, []]; commits.append(cur); continue
        if not line.strip() or cur is None: continue
        st, p = line.split("\t", 1); m = pat.match(p)
        if m: cur[3].append((st[0], next(g for g in m.groups() if g).lower().replace("-", "_")))
    cnt = collections.Counter(); entry = {}; exits = []; open_exit = {}
    for h, d, s, ch in commits:
        born, died = set(), set()
        for st, k in ch:
            b = cnt[k] > 0; cnt[k] += 1 if st == "A" else -1; a = cnt[k] > 0
            if a and not b: born.add(k)
            if b and not a: died.add(k)
        for k in sorted(died - born):
            exits.append({"ecosystem": name, "module": k, "exit_date": d, "exit_commit": h, "subject": s[:200],
                          "same_commit_adds": len(born - died), "same_commit_exits": len(died - born),
                          "added_keys": " ".join(sorted(born - died))[:300], "return_date": "", "gap_days": ""})
            open_exit[k] = len(exits) - 1
        for k in sorted(born - died):
            if k not in entry: entry[k] = d
            elif k in open_exit:
                e = exits[open_exit.pop(k)]; e["return_date"] = d
    import datetime as dt
    for e in exits:
        if e["return_date"]:
            e["gap_days"] = (dt.date.fromisoformat(e["return_date"]) - dt.date.fromisoformat(e["exit_date"])).days
    mods = [{"ecosystem": name, "module": k, "entry_date": v, "live_at_head": int(cnt[k] > 0), "head_date": head}
            for k, v in sorted(entry.items())]
    return exits, mods

if __name__ == "__main__":
    outdir = sys.argv[1]
    specs = [tuple([a.split("=", 1)[0]] + a.split("=", 1)[1].split("|", 2)) for a in sys.argv[2:]]
    with Pool(min(len(specs), os.cpu_count() or 1)) as p:
        res = p.map(scan, specs)
    ex = [r for e, _ in res for r in e]; mo = [r for _, m in res for r in m]
    for fn, rows in (("screen-exits.csv", ex), ("screen-modules.csv", mo)):
        with open(os.path.join(outdir, fn), "w", newline="") as f:
            w = csv.DictWriter(f, fieldnames=list(rows[0])); w.writeheader(); w.writerows(rows)
    for (e, m), s in zip(res, specs): print(s[0], "modules", len(m), "exits", len(e))
