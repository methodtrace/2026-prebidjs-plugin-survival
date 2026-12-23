"""Summarize owner_activity.py output: active share, and return rate of active and inactive modules."""
import csv, sys, collections
rows = list(csv.DictReader(open(sys.argv[1])))
def tab(win, T, minGap):
    out = []
    by = collections.defaultdict(list)
    for r in rows: by[r["ecosystem"]].append(r)
    tot = collections.Counter()
    for eco, rs in by.items():
        c = collections.Counter()
        for r in rs:
            a = r[f"days_since_t{T}"] != "" and int(r[f"days_since_t{T}"]) <= win
            ret = r["gap_days"] != "" and int(r["gap_days"]) >= minGap
            c[(a, ret)] += 1; tot[(eco == "prebid.js", a, ret)] += 1
        na = c[(True, True)] + c[(True, False)]; ni = c[(False, True)] + c[(False, False)]
        out.append((eco, len(rs), na, na / len(rs), c[(True, True)], na, c[(False, True)], ni))
    return out, tot
def fmt(x, n): return f"{x}/{n} ({x/n:.2f})" if n else "0/0"
for win, T, g, label in [(365, 3, 0, "365 d, <=3 modules, any return"),
                         (365, 3, 1, "same-day returns excluded (moves)"),
                         (180, 3, 1, "180 d"), (730, 3, 1, "730 d"), (365, 1, 1, "<=1 module")]:
    out, tot = tab(win, T, g)
    print(f"\n### {label}\n\n| ecosystem | exits | active at removal | returned if active | returned if inactive |\n|---|---|---|---|---|")
    for eco, n, na, sh, ra, na2, ri, ni in out:
        print(f"| {eco} | {n} | {na} ({sh:.2f}) | {fmt(ra, na2)} | {fmt(ri, ni)} |")
    for pb in (True, False):
        ra = tot[(pb, True, True)]; na = ra + tot[(pb, True, False)]; ri = tot[(pb, False, True)]; ni = ri + tot[(pb, False, False)]
        print(f"| {'Prebid.js' if pb else 'all other 16 pooled'} | {na+ni} | {na} ({na/(na+ni):.2f}) | {fmt(ra, na)} | {fmt(ri, ni)} |")
