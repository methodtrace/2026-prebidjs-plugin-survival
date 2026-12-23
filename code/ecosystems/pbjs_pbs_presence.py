"""Prebid.js project removals: was the bidder live in Prebid Server on the removal date?

One row per Prebid.js exit of class project in data/analysis/T4-reentry.csv, returned or not.
  pbs_live       the bidder code in use in Prebid.js when it was removed was a live code in Prebid
                 Server Go or Java that day, as a module's primary code or as an alias of a live module
  pbs_live_firm  the same for any code of the adapter's firm (firm_id in data/firms/code-firm-map.csv)
  firm_codes     bidder codes the firm holds across the three codebases over the whole history
  followup       1 when the exit has at least 365 days of follow-up before the table head; the
                 comparison uses only those rows, so the Prebid 12 as-if exits are out of it

A server code is live from the event that brings it in (add, rename, alias_add, succession) to the one
that takes it out (rename, alias_delete) or to the deletion of its module, which takes its aliases
along. A disable event is a config default, not an exit (data/events/README.md), and is ignored.
Usage: python3 code/ecosystems/pbjs_pbs_presence.py   (from the repo root)
Writes data/ecosystems/pbjs-pbs-presence.csv and prints the cells of Table 5.
"""
import collections
import csv

OUT = "data/ecosystems/pbjs-pbs-presence.csv"


def rows(p):
    with open(p, newline="") as f:
        return list(csv.DictReader(f))


def server_spells(path):
    """code -> [(first day live, first day gone)] for one server."""
    prim, alias, spells = {}, {}, collections.defaultdict(list)  # module -> (code, since); (code, module) -> since

    def close(code, since, day):
        spells[code].append((since, day))

    for e in rows(path):  # the tables are ordered so that a replay in file order reproduces the head
        a, code, ev, day = e["adapter_id"], e["name"].lower(), e["event"], e["date"]
        if ev == "add" and a not in prim:
            prim[a] = (code, day)
        elif ev == "rename" and a in prim:
            close(*prim[a], day)
            prim[a] = (code, day)
        elif ev == "delete" and a in prim:
            close(*prim.pop(a), day)
            for k in [k for k in alias if k[1] == a]:
                close(k[0], alias.pop(k), day)
        elif ev == "alias_add":
            alias.setdefault((code, a), day)
        elif ev == "alias_delete" and (code, a) in alias:
            close(code, alias.pop((code, a)), day)
    for code, since in prim.values():
        close(code, since, "9999-12-31")
    for (code, _), since in alias.items():
        close(code, since, "9999-12-31")
    return spells


def main():
    firm = {r["code"]: r["firm_id"] for r in rows("data/firms/code-firm-map.csv")}
    size = collections.Counter(firm.values())
    by_code, by_firm = collections.defaultdict(list), collections.defaultdict(list)
    for f in ("data/events/pbs-go-events.csv", "data/events/pbs-java-events.csv"):
        for code, sp in server_spells(f).items():
            by_code[code] += sp
            by_firm[firm.get(code, code)] += sp
    name = {(e["adapter_id"], e["date"]): e["name"].lower() for p in ("pbjs-events.csv", "pbjs-pending-prebid12.csv")
            for e in rows("data/events/" + p) if e["event"] == "delete"}
    head = "2026-12-20"  # the as-if date of the prebid-12.0 removals
    name.update({(e["adapter_id"], head): e["name"].lower() for e in rows("data/events/pbjs-pending-prebid12.csv")})
    live = lambda sp, d: int(any(s <= d < e for s, e in sp))
    out = []
    for r in rows("data/analysis/T4-reentry.csv"):
        if r["platform"] != "pbjs" or r["exit_class"] != "project":
            continue
        d, code = r["exit_date"], name[r["adapter_id"], r["exit_date"]]
        f = firm[code]
        out.append({"adapter_id": r["adapter_id"], "bidder_code": code, "exit_date": d, "major_release": r["major_release"],
                    "reentered": r["reentered"], "reentry_date": r["reentry_date"], "days": r["days"] if r["reentered"] == "1" else "",
                    "firm_id": f, "firm_codes": size[f], "followup": int(d <= "2025-12-20"),
                    "pbs_live": live(by_code.get(code, []), d), "pbs_live_firm": live(by_firm.get(f, []), d)})
    with open(OUT, "w", newline="") as fh:
        w = csv.DictWriter(fh, list(out[0]), lineterminator="\n")
        w.writeheader()
        w.writerows(out)
    done = [r for r in out if r["followup"]]
    cell = lambda s: f"{sum(r['reentered'] == '1' for r in s)} of {len(s)}"
    for lab, sel in [("1.0", lambda r: r["major_release"] == "1.0"), ("3.0", lambda r: r["major_release"] == "3.0"),
                     ("5.0", lambda r: r["major_release"] == "5.0"), ("all", lambda r: True), ("one code", lambda r: r["firm_codes"] == 1),
                     ("2-3 codes", lambda r: 2 <= r["firm_codes"] <= 3), ("4+ codes", lambda r: r["firm_codes"] >= 4)]:
        s = [r for r in done if sel(r)]
        print(f"{lab:10}", *(f"{k}: live {cell([r for r in s if r[k]])}, not {cell([r for r in s if not r[k]])};" for k in ("pbs_live", "pbs_live_firm")))
    p12 = [r for r in out if not r["followup"]]
    print("12.0 project removals live in Prebid Server:", sum(r["pbs_live"] for r in p12), "of", len(p12))


if __name__ == "__main__":
    main()
