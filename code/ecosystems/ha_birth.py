"""Home Assistant: the date each integration first appeared in any layout.

Before the 2019 restructure (February to April 2019) an integration lived as
homeassistant/components/<domain>.py, as a package homeassistant/components/<domain>/, or as platform
files homeassistant/components/<entity domain>/<domain>.py (sensor/fedex.py). The event table starts
an integration at its first package (__init__.py); this file gives the earlier birth, so survival
counts age from the first appearance. Exits of old-layout integrations removed before they were
ever packaged are not observed (data/ecosystems/README.md, known limits).

Usage: python3 code/ecosystems/ha_birth.py <bare clone> data/ecosystems
"""
import csv, os, re, subprocess, sys

repo, outdir = sys.argv[1:3]
events = list(csv.DictReader(open(os.path.join(outdir, "home-assistant-events.csv"))))
domains = {e["name"] for e in events} | {e["adapter_id"] for e in events}
out = subprocess.run(["git", "-C", repo, "log", "--first-parent", "--diff-merges=first-parent", "--no-renames",
                      "--diff-filter=A", "--name-only", "--reverse", "--format=%x01%H%x02%cI", "dev", "--",
                      "homeassistant/components/"], capture_output=True, text=True, check=True).stdout
first = {}
for block in out.split("\x01")[1:]:
    head, *paths = block.split("\n")
    sha, date = head.split("\x02")
    for p in paths:
        parts = p.split("/")
        if len(parts) < 3 or not p.endswith(".py"):
            continue
        cands = []
        if len(parts) == 3:                                   # components/<domain>.py
            cands.append(parts[2][:-3])
        elif len(parts) == 4:
            cands.append(parts[2])                            # components/<domain>/<file>.py
            if parts[3] != "__init__.py":
                cands.append(parts[3][:-3])                   # components/<entity domain>/<domain>.py
        for c in cands:
            if c in domains and c not in first:
                first[c] = (date[:10], sha, p)
with open(os.path.join(outdir, "home-assistant-birth.csv"), "w", newline="") as f:
    w = csv.writer(f)
    w.writerow(["adapter_id", "birth_date", "birth_commit", "birth_path"])
    for e in events:
        if e["event"] == "add" and not e["note"]:
            b = first.get(e["name"])
            if b and b[0] < e["date"]:
                w.writerow([e["adapter_id"], b[0], b[1], b[2]])
            else:
                w.writerow([e["adapter_id"], e["date"], e["commit"], e["path"] + "/__init__.py"])
print("birth rows written;", sum(1 for d in domains if d in first), "domains with an old-layout first path")
