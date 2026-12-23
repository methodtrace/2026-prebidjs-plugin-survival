"""Within Prebid.js: one row per removal with the factors that could separate the ones that came back.

Population: Prebid.js exits in data/ecosystems/notice/notice-signal.csv (script-only, moves dropped).
Factors: release of the removing commit (1.0, 3.0, 5.0, other), age at removal, lines removed,
commits to the adapter file in the year before removal (restore-cost.csv), whether a commit touching at
most three adapters touched it in that year (owner-activity/exits-activity.csv), live Prebid Server
adapter for the same bidder and the firm's number of bidder codes (pbjs-pbs-presence.csv, which holds
only removals the project decided), and, for the three batch releases, whether any archived ads.txt file
listed the bidder by name (ads-txt/removed-adapters.csv). return_model.py fits the model.
Usage: pbjs_return_factors.py   (run from the repo root)
"""
import csv, re, datetime as dt

REL = {"377c4c21f": "1.0", "2cd86073a": "3.0", "412277f72": "5.0"}
rc = {(r["module"], r["exit_date"]): r for r in csv.DictReader(open("data/ecosystems/restore-cost/restore-cost.csv")) if r["ecosystem"] == "prebid.js"}
pb = {(r["adapter_id"].lower().replace("-", "_"), r["exit_date"]): r for r in csv.DictReader(open("data/ecosystems/pbjs-pbs-presence.csv"))}
ad = {(r["release"], r["adapter"].lower().replace("-", "_")): r for r in csv.DictReader(open("data/ecosystems/ads-txt/removed-adapters.csv"))}
# the presence table names an adapter by its identity, the screen by its file name on the day it was deleted
key = lambda v: v.lower().replace("-", "_")
stem = lambda path: key(re.sub(r"(BidAdapter)?\.js$", "", path.split("/")[-1]))
ident = {(stem(e["path"]), e["date"]): key(e["adapter_id"]) for e in csv.DictReader(open("data/events/pbjs-events.csv")) if e["event"] == "delete"}
act = {(r["module"], r["exit_date"]): r["days_since_t3"] for r in csv.DictReader(open("data/ecosystems/owner-activity/exits-activity.csv")) if r["ecosystem"] == "prebid.js"}
rows = []
for r in csv.DictReader(open("data/ecosystems/notice/notice-signal.csv")):
    if r["ecosystem"] != "prebid.js": continue
    k = (r["module"], r["exit_date"]); c = rc.get(k, {})
    # some tables date a commit in local time, others in UTC: allow one day either way
    days = [(dt.date.fromisoformat(r["exit_date"]) + dt.timedelta(days=i)).isoformat() for i in (0, 1, -1)]
    who = next((ident[r["module"], d] for d in days if (r["module"], d) in ident), r["module"])
    p = next((pb[who, d] for d in days if (who, d) in pb), None)
    t3 = act[k]
    rel = REL.get(r["source_commit"][:9], "other")
    a = ad.get((rel, who)) or ad.get((rel, r["module"]))
    rows.append({"module": r["module"], "exit_date": r["exit_date"], "release": rel, "commit": r["source_commit"][:9],
                 "returned": int(r["return_date"] != ""),
                 "age_days": c.get("age_days", ""), "removed_lines": c.get("removed_lines", ""), "commits_prior_year": c.get("commits_prior_year", ""),
                 "targeted_commit_prior_year": int(t3 != "" and int(t3) <= 365),
                 "pbs_live": p["pbs_live"] if p else "", "firm_codes": p["firm_codes"] if p else "",
                 "adstxt_listed": (int(int(a["sites_listing_name"]) > 0) if a else "")})
with open("data/ecosystems/restore-cost/pbjs-return-factors.csv", "w", newline="") as f:
    w = csv.DictWriter(f, fieldnames=list(rows[0])); w.writeheader(); w.writerows(rows)

out = ["# Within Prebid.js: factors of return after removal", "",
       "Descriptive. Built by code/ecosystems/pbjs_return_factors.py from restore-cost.csv, pbjs-pbs-presence.csv and ads-txt/removed-adapters.csv. Row data: pbjs-return-factors.csv. The model is in return-model.csv.", ""]
# raw shares by release
out += ["## Return share by release", "", "| release | removals | returned |", "|---|---|---|"]
for rel in ("1.0", "3.0", "5.0", "other"):
    s = [r for r in rows if r["release"] == rel]
    out.append(f"| {rel} | {len(s)} | {sum(r['returned'] for r in s)} ({sum(r['returned'] for r in s) / len(s):.2f}) |")
# terciles within release for each continuous factor
def strat(f):
    lines = []
    for rel in ("1.0", "3.0", "5.0", "other"):
        s = [r for r in rows if r["release"] == rel and r[f] != ""]
        if len(s) < 15: continue
        v = sorted(float(r[f]) for r in s); cut = (v[len(v) // 3], v[2 * len(v) // 3])
        g = [[r for r in s if float(r[f]) <= cut[0]], [r for r in s if cut[0] < float(r[f]) <= cut[1]], [r for r in s if float(r[f]) > cut[1]]]
        lines.append(f"| {rel} | " + " | ".join(f"{sum(r['returned'] for r in x)}/{len(x)}" for x in g) + f" | {cut[0]:.0f}, {cut[1]:.0f} |")
    return lines
for f, lab in (("age_days", "age at removal (days)"), ("removed_lines", "lines removed"), ("commits_prior_year", "commits in the prior year")):
    out += ["", f"## Returned by tercile of {lab}, within release", "", "| release | low | middle | high | cut points |", "|---|---|---|---|---|"] + strat(f)
out += ["", "## Binary factors within release", "", "| release | factor | yes: returned | no: returned |", "|---|---|---|---|"]
for rel in ("1.0", "3.0", "5.0", "other"):
    for f, yes in (("targeted commit in the prior year", lambda r: r["targeted_commit_prior_year"] == 1), ("pbs_live", lambda r: r["pbs_live"] == "1"), ("firm has 2+ codes", lambda r: r["firm_codes"] not in ("", "1")), ("ads.txt lists bidder name", lambda r: r["adstxt_listed"] == 1)):
        s = [r for r in rows if r["release"] == rel and (r["adstxt_listed"] != "" if f.startswith("ads") else r["pbs_live"] != "")]
        if not s: continue
        y = [r for r in s if yes(r)]; n = [r for r in s if not yes(r)]
        out.append(f"| {rel} | {f} | {sum(r['returned'] for r in y)}/{len(y)} | {sum(r['returned'] for r in n)}/{len(n)} |")

open("data/ecosystems/restore-cost/pbjs-return-factors.md", "w").write("\n".join(out) + "\n")
print("\n".join(out))
