"""Removals and returns counted by scripts alone, next to the curated tables, for all 17 ecosystems.

  all          every module key a path rule matches; a removal is the commit that deletes the key's last
               file, a return is a later commit that brings the key back. No labels of any kind.
  rules        the same, less two groups that published rules take out:
               moves     the key is back on the day it was removed
               messages  the subject line of the removing commit matches the "reverted" or
                         "restructure" pattern in screen_classify.py
  curated      the tables behind the paper's headline numbers (comparison_stats.py)
Also counts removals by the number of keys the same commit removed.

Usage: python3 code/ecosystems/script_only_counts.py   (from the repo root)
Writes data/ecosystems/comparison/{script-only-counts,batch-size}.csv
"""
import csv
import sys
from collections import Counter, defaultdict

sys.path[:0] = ["code/ecosystems", "code/analysis"]
import screen_classify as K  # noqa: E402

S = "data/ecosystems/screen/"
OUT = "data/ecosystems/comparison/"
BATCH = ((1, 1), (2, 9), (10, 49), (50, 10 ** 6))


def rows(p):
    with open(p, newline="") as f:
        return list(csv.DictReader(f))


def write(name, head, body):
    with open(OUT + name, "w", newline="") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(head)
        w.writerows(body)


def main():
    msg = {(r["ecosystem"], r["commit"]): r["message"] for r in rows(S + "exit-messages.csv")}
    ex = []
    for e in rows(S + "screen-exits.csv"):
        eco = e["ecosystem"]
        ex.append((eco, e["exit_commit"], e["exit_date"], e["return_date"], msg.get((eco, e["source_commit"]), "")))
    for e in rows("data/ecosystems/camel/camel-exits.csv"):
        ex.append(("camel", e["exit_commit"], e["exit_date"], e["return_date"], e["exit_subject"]))
    size = Counter((e[0], e[1]) for e in ex)
    t, batch = defaultdict(Counter), defaultdict(Counter)
    for eco, commit, out, back, text in ex:
        kept = back != out and K.classify(text)[0] not in ("reverted", "restructure")
        n = size[eco, commit]
        lo = next(a for a, b in BATCH if a <= n <= b)
        for g in (eco, "other 16") if eco != "prebid.js" else (eco,):
            t[g]["n"] += 1
            t[g]["r"] += bool(back)
            t[g]["kn"] += kept
            t[g]["kr"] += kept and bool(back)
            if kept:
                batch[g, lo]["n"] += 1
                batch[g, lo]["r"] += bool(back)
                batch[g, lo][commit] = 1
    cur = {r["ecosystem"]: r for r in rows(OUT + "estimates.csv") if r["population"] == "curated" and r["years"] == "5"}
    order = [e for e in t if e != "other 16"] + ["other 16"]
    pc = lambda r, n: round(r / n, 4) if n else ""
    write("script-only-counts.csv", "ecosystem all_removals all_returned all_share rules_removals rules_returned rules_share curated_removals curated_returned curated_share".split(),
          [[e, t[e]["n"], t[e]["r"], pc(t[e]["r"], t[e]["n"]), t[e]["kn"], t[e]["kr"], pc(t[e]["kr"], t[e]["kn"]),
            cur[e]["exits"], cur[e]["returned"], pc(int(cur[e]["returned"]), int(cur[e]["exits"]))] for e in order])
    write("batch-size.csv", "ecosystem keys_removed_by_commit removals returned share commits".split(),
          [[g, f"{lo}" if lo == hi else f"{lo}+" if hi > 10 ** 5 else f"{lo}-{hi}", b["n"], b["r"], pc(b["r"], b["n"]), len(b) - 2]
           for g in ("prebid.js", "camel", "other 16") for lo, hi in BATCH if (b := batch.get((g, lo)))])


if __name__ == "__main__":
    main()
