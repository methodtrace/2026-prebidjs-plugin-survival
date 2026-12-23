"""Where modules stand at age five, by counting them. No survival model.

Takes every module whose history can be followed from entry to age five and counts three groups: never
removed by then, removed and back in the tree, removed and out. For Prebid.js it repeats the count by
the major release before which the adapter entered, at two and five years. Also counts distinct modules
behind the removals, because one module can be removed more than once.

Usage: python3 code/ecosystems/direct_counts.py   (from the repo root)
Writes data/ecosystems/comparison/{status-at-age,prebid-entry-cohorts,distinct-modules}.csv
"""
import csv
import datetime as dt
import sys

sys.path[:0] = ["code/ecosystems", "code/analysis"]
import comparison_stats as S  # noqa: E402

OUT = "data/ecosystems/comparison/"
RELEASES = (("before 1.0", "2017-12-07"), ("1.0 to 3.0", "2019-12-11"), ("3.0 to 5.0", "2021-06-10"), ("5.0 or later", "9999-12-31"))


def status(hs, years):
    """n followed to that age, never removed, back in the tree, out of the tree"""
    a, n, never, back = years * S.YEAR, 0, 0, 0
    for h in hs:
        if h["entry"] or h["end"] < a:  # entered the record late, or not observed that long
            continue
        n += 1
        if not h["ex"] or h["ex"][0][0] > a:
            never += 1
        elif any(s <= a <= t for s, t, _ in h["iv"]):
            back += 1
    return n, never, back, n - never - back


def main():
    U = {"prebid.js": S.curated_prebid("pbjs"), "pbs-go": S.curated_prebid("pbs-go"), "otel": S.curated_deep("otel-contrib"),
         "telegraf": S.curated_deep("telegraf"), "home-assistant": S.curated_deep("home-assistant")}
    U.update({e: S.curated_screened(e) for e in S.SCREENED})
    U["camel"] = S.camel(True)
    U["other 16"] = [h for e in U if e != "prebid.js" for h in U[e]]

    def write(name, head, body):
        with open(OUT + name, "w", newline="") as f:
            w = csv.writer(f, lineterminator="\n")
            w.writerow(head)
            w.writerows(body)

    write("status-at-age.csv", "ecosystem years followed never_removed back out".split(),
          [(e, y, *status(h, y)) for e, h in U.items() for y in (2, 5)])
    write("distinct-modules.csv", "ecosystem removals modules_removed modules_returned".split(),
          [(e, sum(len(m["ex"]) for m in h), sum(bool(m["ex"]) for m in h), sum(any(x[1] is not None for x in m["ex"]) for m in h))
           for e, h in U.items()])
    end = S.C.END["pbjs"]
    body = []
    lo = "0000"
    for lab, hi in RELEASES:
        hs = [h for h in U["prebid.js"] if lo <= (end - dt.timedelta(days=h["end"])).isoformat() < hi]
        lo = hi
        body += [(lab, y, *status(hs, y)) for y in (2, 5)]
    write("prebid-entry-cohorts.csv", "entered years followed never_removed back out".split(), body)


if __name__ == "__main__":
    main()
