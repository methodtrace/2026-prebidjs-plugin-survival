"""Prebid.js re-entries: who wrote the returning code, what its message says, how long it took.

Inputs: data/analysis/T4-reentry.csv, data/events/pbjs-events.csv, a bare clone of prebid/Prebid.js.
For each re-entered exit: the re-entry commit's author and message; whether that author had committed
to the adapter's file before the exit (a returning owner); whether the author is a core committer
(top 30 by commits outside modules/*BidAdapter*); and whether the message frames the return as an
update to a new Prebid version. Usage: pbjs_reentry_evidence.py <clone> <out.csv>
"""
import csv, collections, re, subprocess, sys
repo, out = sys.argv[1:3]
def git(*a): return subprocess.run(["git", "-C", repo] + list(a), capture_output=True, text=True, errors="replace").stdout
T4 = [r for r in csv.DictReader(open("data/analysis/T4-reentry.csv")) if r["platform"] == "pbjs" and r["reentered"] == "1"]
EV = list(csv.DictReader(open("data/events/pbjs-events.csv")))
paths = collections.defaultdict(set)
for e in EV:
    if e["platform"] == "pbjs" and e["path"]: paths[e["adapter_id"]].add(e["path"])
core = collections.Counter()
for line in git("log", "--no-merges", "--format=%ae", "--", ".", ":(exclude)modules/*BidAdapter*").splitlines():
    core[line.lower()] += 1
CORE = {a for a, _ in core.most_common(30)}
VER = re.compile(r"(prebid|pbjs)?\s*v?(1|2|3|4|5|6|7|8|9|10)\.(0|x)\b|\bupgrad|\bmigrat|\bport(ed|ing)?\b|\bupdate[sd]? .{0,40}(adapter|for)|compliant|\bagain\b|\bre-?add|\brestore|\brevive|\bbring back", re.I)
rows = []
for r in T4:
    h = r["reentry_commit"]
    an, ae, body = (git("show", "-s", "--format=%an%x1f%ae%x1f%B", h).split("\x1f", 2) + ["", "", ""])[:3]
    ae = ae.lower()
    prior = set()
    for p in paths.get(r["adapter_id"], []):
        for line in git("log", "--format=%ae", "--until=" + r["exit_date"], "--", p).splitlines(): prior.add(line.lower())
    subj = body.strip().splitlines()[0] if body.strip() else ""
    rows.append(dict(adapter_id=r["adapter_id"], exit_date=r["exit_date"], exit_class=r["exit_class"], major_release=r["major_release"],
                     reentry_date=r["reentry_date"], days=r["days"], reentry_commit=h, reentry_pr=r["reentry_pr"],
                     author_email=ae, author_domain=ae.split("@")[-1], returning_owner=int(ae in prior),
                     core_committer=int(ae in CORE), version_update=int(bool(VER.search(subj + " " + body[:400]))), subject=subj[:160]))
with open(out, "w", newline="") as f:
    w = csv.DictWriter(f, list(rows[0])); w.writeheader(); w.writerows(rows)
P = [x for x in rows if x["exit_class"] == "project"]
for name, S in (("all re-entries", rows), ("after project removals", P)):
    n = len(S)
    print(f"{name}: n={n} returning owner {sum(x['returning_owner'] for x in S)} core committer {sum(x['core_committer'] for x in S)} "
          f"version-update message {sum(x['version_update'] for x in S)}; median days {sorted(int(x['days']) for x in S)[n//2]}")
for rel in ("1.0", "3.0", "5.0"):
    S = [x for x in P if x["major_release"] == rel]
    if S: print(rel, len(S), "owner", sum(x["returning_owner"] for x in S), "core", sum(x["core_committer"] for x in S),
                "version msg", sum(x["version_update"] for x in S), "median days", sorted(int(x["days"]) for x in S)[len(S)//2])
