"""Owner-activity test. Uniform raw screen over bare clones.

For each module key: presence from first-parent A/D counts, netted per commit; exits and returns as in
reentry_screen.py. Activity = dates of targeted commits (touching <= T module keys)
strictly before the exit date. Usage: owner_activity.py <out.csv> <name=repo|ref|regex>...
"""
import bisect, collections, csv, datetime as dt, os, re, subprocess, sys
from multiprocessing import Pool

def scan(spec):
    name, repo, ref, rx = spec
    pat = re.compile(rx)
    out = subprocess.run(["git", "-C", repo, "log", ref, "--first-parent", "--diff-merges=first-parent",
                          "--no-renames", "--name-status", "--reverse", "--format=C %h %cI"],
                         capture_output=True, text=True).stdout
    commits = []; cur = None
    for line in out.splitlines():
        if line.startswith("C "):
            _, h, d = line.split(); cur = [h, d[:10], []]; commits.append(cur); continue
        if not line.strip() or cur is None: continue
        st, p = line.split("\t", 1)
        m = pat.match(p)
        if not m: continue
        k = next(g for g in m.groups() if g).lower().replace("-", "_")
        cur[2].append((st[0], k))
    cnt = collections.Counter(); seen = set(); touch = {1: collections.defaultdict(list), 3: collections.defaultdict(list)}
    exits = []; lastexit = {}; returns = {}
    for h, d, ch in commits:
        keys = {k for _, k in ch}
        for T in (1, 3):
            if 0 < len(keys) <= T:
                for k in keys: touch[T][k].append(d)
        # Net the commit's adds and deletes per key before testing presence, so a
        # commit that deletes one file of a module and adds another is not an exit.
        net = collections.Counter()
        for st, k in ch:
            if st == "A": net[k] += 1
            elif st == "D": net[k] -= 1
        for k in sorted(keys):
            before = cnt[k] > 0
            cnt[k] += net[k]
            after = cnt[k] > 0
            if after and not before:
                if k in lastexit and lastexit[k] is not None:
                    i = lastexit[k]; returns[i] = d; lastexit[k] = None
                seen.add(k)
            if before and not after:
                exits.append((k, d, h)); lastexit[k] = len(exits) - 1
    D = dt.date.fromisoformat
    rows = []
    for i, (k, d, h) in enumerate(exits):
        r = {"ecosystem": name, "module": k, "exit_date": d, "exit_commit": h,
             "return_date": returns.get(i, ""),
             "gap_days": (D(returns[i]) - D(d)).days if i in returns else ""}
        for T in (1, 3):
            ds = touch[T][k]; j = bisect.bisect_left(ds, d)  # strictly before exit date
            last = ds[j - 1] if j else ""
            r[f"last_targeted_t{T}"] = last
            r[f"days_since_t{T}"] = (D(d) - D(last)).days if last else ""
        rows.append(r)
    return name, len(seen), rows

if __name__ == "__main__":
    out = sys.argv[1]
    specs = [tuple([a.split("=", 1)[0]] + a.split("=", 1)[1].split("|", 2)) for a in sys.argv[2:]]
    with Pool(min(len(specs), os.cpu_count() or 1)) as p:
        res = p.map(scan, specs)
    allrows = [r for _, _, rows in res for r in rows]
    with open(out, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(allrows[0])); w.writeheader(); w.writerows(allrows)
    for n, ids, rows in res: print(n, "ids", ids, "exits", len(rows))
