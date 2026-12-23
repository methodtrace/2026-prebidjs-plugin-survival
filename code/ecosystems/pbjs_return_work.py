"""When did the work on each returning Prebid.js adapter start: before or after the deletion?

For every return after 1.0, 3.0 and 5.0 this reads the head of the pull request that brought the adapter
back (refs/pull/N/head) and takes the earliest author date among its own commits, those not on the main
line before the return, that touch the adapter's file. Commits no newer than the last change the main line made to that file before the
deletion are left out: a fork often still carries work that had been squash-merged long ago. An author date says when a commit was first
written, so a squashed or amended branch can make the work look later than it was.

Usage: python3 code/ecosystems/pbjs_return_work.py <Prebid.js clone, commits and trees are enough>
Writes data/ecosystems/pbjs-return-work.csv and prints a summary by release.
"""
import csv
import datetime as dt
import os
import statistics as st
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor


TIP = {"1.0": "377c4c21f", "3.0": "2cd86073a", "5.0": "412277f72"}  # the commit that removed the adapters


def git(*a):
    p = subprocess.run(["git", "-C", REPO, *a], capture_output=True, text=True, errors="replace")
    if p.returncode:
        raise RuntimeError(p.stderr[-300:])
    return p.stdout


def started(r):
    back = r["reentry_commit"]
    paths = [l for l in git("show", "-m", "--first-parent", "--no-renames", "--diff-filter=A", "--name-only", "--format=", back).split()
             if l.endswith("BidAdapter.js") and l.startswith("modules/")]
    want = [p for p in paths if p == f"modules/{r['adapter_id']}BidAdapter.js"] or paths
    if not r["reentry_pr"] or not want:
        return ""
    days = git("log", f"refs/pr/{r['reentry_pr']}", "--not", back + "^1", "--no-merges", "--format=%at", "--", *want).split()
    gone = TIP[r["major_release"]]
    landed = git("log", gone + "^1", "--no-merges", "--full-history", "-1", "--format=%ct", "--", f"modules/{r['adapter_id']}BidAdapter.js").split()
    days = [t for t in days if not landed or int(t) > int(landed[0])]
    return dt.datetime.fromtimestamp(min(map(int, days)), dt.timezone.utc).date().isoformat() if days else ""


def main():
    with open("data/ecosystems/pbjs-reentry-evidence.csv", newline="") as f:
        ev = [r for r in csv.DictReader(f) if r["major_release"] in ("1.0", "3.0", "5.0") and r["exit_class"] == "project"]
    have = set(git("for-each-ref", "--format=%(refname)", "refs/pr").split())
    need = sorted({f"+refs/pull/{r['reentry_pr']}/head:refs/pr/{r['reentry_pr']}" for r in ev
                   if r["reentry_pr"] and f"refs/pr/{r['reentry_pr']}" not in have})
    if need:
        git("fetch", "-q", "--no-tags", "origin", *need)
    with ThreadPoolExecutor(os.cpu_count()) as pool:
        first = list(pool.map(started, ev))
    d = dt.date.fromisoformat
    out = [(r["major_release"], r["adapter_id"], r["exit_date"], r["reentry_date"], r["reentry_pr"], s,
            (d(s) - d(r["exit_date"])).days if s else "") for r, s in zip(ev, first)]
    with open("data/ecosystems/pbjs-return-work.csv", "w", newline="") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow("release adapter exit_date return_date pull_request first_commit_date days_after_deletion".split())
        w.writerows(out)
    for rel in ("1.0", "3.0", "5.0", "all"):
        s = [o for o in out if rel in (o[0], "all")]
        k = [o[6] for o in s if o[6] != ""]
        merge = [(d(o[3]) - d(o[5])).days for o in s if o[5]]
        print(f"{rel}: {len(s)} returns, dated {len(k)}, first commit before the deletion {sum(x < 0 for x in k)}, "
              f"same day or later {sum(x >= 0 for x in k)}, median start {st.median(k)} days, median start to merge {st.median(merge)} days")


if __name__ == "__main__":
    REPO = sys.argv[1]
    main()
