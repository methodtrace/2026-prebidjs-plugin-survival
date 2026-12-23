"""Does the contrast depend on follow-up, on the reason for removal, on identity rules or on the three purges?

Four tables from the curated histories of comparison_stats.py:
  fixed-followup.csv   removals followed for at least 90, 365 or 730 days, and the share back within that time
  return-by-reason.csv returns by whether the project removed the module for missing a rule
  identity-rules.csv   the headline under stricter and looser rules for what counts as the same module
  purge-share.csv      which of the adapters back at age five were last removed by 1.0, 3.0 or 5.0, and the
                       modeled gap with all three left out and by entry before or after 5.0
Usage: python3 code/ecosystems/robustness.py   (from the repo root, after comparison_stats.py)
"""
import csv
import datetime as dt
import sys
from collections import Counter, defaultdict

import numpy as np

sys.path[:0] = ["code/ecosystems", "code/analysis"]
import comparison_stats as S  # noqa: E402

OUT = "data/ecosystems/comparison/"
FIRMWARE = ("coreboot", "u-boot")
PURGES = ("377c4c21f", "2cd86073a", "412277f72")
SUCC = 11  # real removals whose name went to a new implementation: ten in Camel, one in Airbyte
RULE = {"not_ported_api", "rule_noncompliant"}


def write(name, head, body):
    with open(OUT + name, "w", newline="") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(head)
        w.writerows(body)


def histories():
    U = {"prebid.js": S.curated_prebid("pbjs"), "pbs-go": S.curated_prebid("pbs-go"), "otel": S.curated_deep("otel-contrib"),
         "telegraf": S.curated_deep("telegraf"), "home-assistant": S.curated_deep("home-assistant")}
    U.update({e: S.curated_screened(e) for e in S.SCREENED})
    U["camel"] = S.camel(True)
    return U


def groups(e):
    return ["prebid.js"] if e == "prebid.js" else ["other 16", "firmware" if e in FIRMWARE else "other software"]


def reasons():
    """(ecosystem, module, exit commit) -> reason. Screened exits are keyed by first-parent and source commit."""
    out = {}
    for r in S.C.rows("data", "analysis", "master-only", "T4-reentry.csv"):
        if r["platform"] in ("pbjs", "pbs-go"):
            out[{"pbjs": "prebid.js"}.get(r["platform"], r["platform"]), r["adapter_id"], r["exit_date"]] = r["reason"]
    for r in S.C.rows("data", "ecosystems", "exits-classified.csv"):
        out[{"otel-contrib": "otel"}.get(r["platform"], r["platform"]), r["adapter_id"], r["exit_date"]] = r["reason"]
    for r in S.C.rows("data", "ecosystems", "camel", "camel-exits.csv"):
        out["camel", r["module"], r["exit_date"]] = r["reason"]
    for r in S.C.rows("data", "ecosystems", "screen", "exit-reasons.csv"):
        if r["ecosystem"] in S.SCREENED:
            out[r["ecosystem"], r["module"], r["exit_date"]] = r["reason"]
    return out


def gap(hs):
    d = S.Design(hs)
    one = d.curves(np.ones((1, len(hs))))
    f, o = (float(S.at(one[k], 5)[0]) for k in ("first", "occ"))
    return [len(hs), round(f, 6), round(o, 6), round(o - f, 6)]


def count(hs):
    n = sum(len(h["ex"]) for h in hs)
    r = sum(x[1] is not None for h in hs for x in h["ex"])
    a = 5 * S.YEAR
    seen = [h for h in hs if not h["entry"] and h["end"] >= a]
    never = sum(not h["ex"] or h["ex"][0][0] > a for h in seen)
    in_ = sum(any(s <= a <= t for s, t, _ in h["iv"]) for h in seen)
    return [n, r, round(r / n, 4), len(seen), never, in_]


def split(hs, cut):
    """Break a history at every return for which cut(history, exit age) is true."""
    out = []
    for h in hs:
        ex, lo = [], 0
        for a, b, c in h["ex"]:
            if b is not None and cut(h, a):
                out.append(S.history(dt.date(2000, 1, 1), [(day(x), day(y) if y is not None else None, z) for x, y, z in shift(ex, lo)] +
                                     [(day(a - lo), None, c)], day(h["end"] - lo), key=h["key"]))
                ex, lo = [], b
            else:
                ex.append((a, b, c))
        out.append(S.history(dt.date(2000, 1, 1), [(day(x), day(y) if y is not None else None, z) for x, y, z in shift(ex, lo)],
                             day(h["end"] - lo), key=h["key"]))
    return out


def day(a):
    return dt.date(2000, 1, 1) + dt.timedelta(days=int(a))


def shift(ex, lo):
    return [(a - lo, None if b is None else b - lo, c) for a, b, c in ex]


def main():
    U = histories()
    # 1. the same follow-up for every removal
    t = defaultdict(Counter)
    for e, hs in U.items():
        for h in hs:
            for a, b, _ in h["ex"]:
                for d in (90, 365, 730):
                    if h["end"] - a >= d:
                        for g in groups(e):
                            t[g, d]["n"] += 1
                            t[g, d]["r"] += b is not None and b - a <= d
    write("fixed-followup.csv", "group days removals returned share".split(),
          [(g, d, t[g, d]["n"], t[g, d]["r"], round(t[g, d]["r"] / t[g, d]["n"], 4)) for g in ("prebid.js", "other 16", "other software", "firmware") for d in (90, 365, 730)])
    # 2. removed for a rule, or for anything else
    why, t = reasons(), defaultdict(Counter)
    for e, hs in U.items():
        for h in hs:
            for a, b, _ in h["ex"]:
                w = why[e, h["key"], (h["last"] - dt.timedelta(days=h["end"] - int(a))).isoformat()]
                k = "rule" if w in RULE else "other"
                for g in groups(e):
                    t[g, k]["n"] += 1
                    t[g, k]["r"] += b is not None
    write("return-by-reason.csv", "group removed_for removals returned share".split(),
          [(g, k, t[g, k]["n"], t[g, k]["r"], round(t[g, k]["r"] / t[g, k]["n"], 4)) for g in ("prebid.js", "other 16", "other software", "firmware") for k in ("rule", "other")])
    # 3. what counts as the same module
    ev = {(r["adapter_id"], r["exit_date"]) for r in S.C.rows("data", "ecosystems", "pbjs-reentry-evidence.csv") if r["return_type"] == "new_submission"}
    strict = split(U["prebid.js"], lambda h, a: (h["key"], (h["last"] - dt.timedelta(days=h["end"] - int(a))).isoformat()) in ev)
    rest = [h for e in U if e != "prebid.js" for h in U[e]]
    head = "population rule removals returned share followed_to_5 never_removed in_tree modules first occ gap".split()
    write("identity-rules.csv", head, [
        ["prebid.js", "main", *count(U["prebid.js"]), *gap(U["prebid.js"])],
        ["prebid.js", "a return submitted as a new adapter is a new module", *count(strict), *gap(strict)],
        ["other 16", "main", *count(rest), *gap(rest)],
        ["other 16", "a new implementation under an old name counts as a return", (n := count(rest))[0], n[1] + SUCC, round((n[1] + SUCC) / n[0], 4)] + [""] * 7])
    # 4. how much rests on the three purges
    P = U["prebid.js"]
    a5, back = 5 * S.YEAR, Counter()
    for h in P:
        if h["end"] >= a5 and h["ex"] and h["ex"][0][0] <= a5 and any(s <= a5 <= t_ for s, t_, _ in h["iv"]):
            last = [x for x in h["ex"] if x[0] <= a5][-1][2][:9]
            back[last if last in PURGES else "other"] += 1
    body = [[f"back at five, last removed by {v}", back[c], "", "", ""] for v, c in zip(("1.0", "3.0", "5.0", "another commit"), PURGES + ("other",))]
    start = lambda h: (h["last"] - dt.timedelta(days=h["end"])).isoformat()
    for lab, hs in (("first removal not in a purge", [h for h in P if not h["ex"] or h["ex"][0][2][:9] not in PURGES]),
                    ("entered before 5.0", [h for h in P if start(h) < "2021-06-10"]), ("entered on or after 5.0", [h for h in P if start(h) >= "2021-06-10"])):
        body.append([lab, *gap(hs)])
    write("purge-share.csv", "row n first occ gap".split(), body)


if __name__ == "__main__":
    main()
