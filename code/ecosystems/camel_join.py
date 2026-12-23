"""Join the raw Camel exits with the hand labels.
Usage: camel_join.py   (run from the repo root; writes data/ecosystems/camel/camel-exits.csv)
"""
import csv
raw = list(csv.DictReader(open("data/ecosystems/camel/camel-exits-raw.csv")))
lab = {(r["module"], r["exit_date"], r["exit_commit"]): r for r in csv.DictReader(open("data/ecosystems/curated/camel-exit-labels.csv"))}
for r in raw:
    l = lab[(r["module"], r["exit_date"], r["exit_commit"])]
    r.update(exit_type=l["exit_type"], reason=l["reason"], return_type=l["return_type"] if r["return_date"] else "", note=l["note"])
with open("data/ecosystems/camel/camel-exits.csv", "w", newline="") as f:
    w = csv.DictWriter(f, fieldnames=list(raw[0])); w.writeheader(); w.writerows(raw)
