"""Apache Camel components: presence, exits and returns from first-parent history.

A component is a directory named camel-* under components/ holding files under src/main/;
the key is that directory's name (hyphens kept). Presence = files under <key>/src/main/,
netted once per commit. Each exit and return records the parent path, so moves between
group directories can be told from real returns. Dates are UTC.
Usage: camel_events.py <clone> <ref> <outdir>
"""
import collections, csv, datetime as dt, os, re, subprocess, sys
repo, ref, outdir = sys.argv[1:4]
PAT = re.compile(r"^components/((?:[^/]+/)*?)(camel-[^/]+)/src/main/")
log = subprocess.run(["git", "-C", repo, "log", ref, "--first-parent", "--diff-merges=first-parent", "--no-renames",
                      "--diff-filter=AD", "--name-status", "--reverse", "--format=C\t%H\t%ct\t%s"],
                     capture_output=True, text=True, errors="replace").stdout
utc = lambda t: dt.datetime.fromtimestamp(int(t), dt.timezone.utc).date().isoformat()
commits = []; cur = None
for line in log.splitlines():
    if line.startswith("C\t"):
        _, h, t, s = (line.split("\t", 3) + [""])[:4]; cur = [h[:11], utc(t), s, []]; commits.append(cur); continue
    if not line.strip() or cur is None: continue
    st, p = line.split("\t", 1); m = PAT.match(p)
    if m: cur[3].append((st[0], m.group(2), m.group(1).rstrip("/")))
cnt = collections.Counter(); parent = collections.defaultdict(collections.Counter)
first = {}; exits = []; openx = {}
for h, d, s, ch in commits:
    net = collections.Counter(); par = collections.defaultdict(collections.Counter)
    for st, k, pa in ch:
        net[k] += 1 if st == "A" else -1; par[k][pa] += 1 if st == "A" else -1
    added_keys = sorted(k for k, v in net.items() if v > 0 and cnt[k] == 0)
    for k in sorted(net):
        before = cnt[k] > 0; cnt[k] += net[k]
        for pa, v in par[k].items(): parent[k][pa] += v
        after = cnt[k] > 0
        if after and not before:
            pa = next((p for p, v in parent[k].items() if v > 0), "")
            if k not in first: first[k] = (d, pa)
            elif k in openx:
                i = openx.pop(k); exits[i].update(return_date=d, return_commit=h, return_subject=s[:150], return_parent=pa)
        if before and not after:
            exits.append({"module": k, "exit_date": d, "exit_commit": h, "exit_subject": s[:150],
                          "exit_parent": max(parent[k], key=lambda p: (parent[k][p] == 0, p)) if parent[k] else "",
                          "same_commit_added": " ".join(added_keys[:8]), "n_removed_in_commit": 0,
                          "return_date": "", "return_commit": "", "return_subject": "", "return_parent": ""})
            openx[k] = len(exits) - 1
by = collections.Counter(e["exit_commit"] for e in exits)
for e in exits: e["n_removed_in_commit"] = by[e["exit_commit"]]
head = commits[-1][1]
os.makedirs(outdir, exist_ok=True)
with open(os.path.join(outdir, "camel-exits-raw.csv"), "w", newline="") as f:
    w = csv.DictWriter(f, fieldnames=list(exits[0])); w.writeheader(); w.writerows(exits)
with open(os.path.join(outdir, "camel-modules.csv"), "w", newline="") as f:
    w = csv.writer(f); w.writerow(["module", "entry_date", "entry_parent", "live_at_head", "head_date"])
    for k, (d, pa) in sorted(first.items()): w.writerow([k, d, pa, int(cnt[k] > 0), head])
print("head", head, commits[-1][0], "keys", len(first), "live", sum(1 for v in cnt.values() if v > 0),
      "exits", len(exits), "modules exited", len({e['module'] for e in exits}), "returns", sum(1 for e in exits if e["return_date"]))
