"""Recompute the numbers quoted in the paper's text from the data tables and compare them.

The tables and figures come from comparison_exhibits.py; this script covers the running text. Each line
prints the claim, the recomputed value and the value in the paper. Exit status 1 if any differ.
Usage: python3 code/manuscript/check_paper_numbers.py
"""
import csv, datetime as dt, os, re, statistics as st, sys
from collections import Counter

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
bad = 0


def rows(p):
    with open(os.path.join(ROOT, "data", *p.split("/")), newline="") as f:
        return list(csv.DictReader(f))


def check(where, claim, got, paper):
    global bad
    ok = got == paper
    bad += not ok
    print(f"{'ok  ' if ok else 'DIFF'} {where:9} {claim}: {got}" + ("" if ok else f"   paper: {paper}"))


NINE = ["activemerchant", "superset", "authjs", "segment", "rudderstack", "n8n", "airbyte", "llamaindex", "langchain"]
SCREENED = NINE + ["coreboot", "u-boot"]
est = {(r["population"], r["ecosystem"]): r for r in rows("ecosystems/comparison/estimates.csv") if r["years"] == "5"}
E = {e: r for (p, e), r in est.items() if p == "curated"}
RAW = {e: r for (p, e), r in est.items() if p == "raw"}
P, O = E["prebid.js"], E["other 16"]
n = lambda r: (int(r["returned"]), int(r["exits"]))
f = lambda x, k: round(float(x), k)
others = [e for e in E if e not in ("prebid.js", "other 16", "screened 11")]

check("abstract", "Prebid.js returns, exits", n(P), (159, 330))
check("abstract", "other 16 returns, exits", n(O), (35, 1625))
check("abstract", "Prebid.js first-exit survival, in-tree, gap", (f(P["first"], 2), f(P["occ"], 2), f(P["gap_occ"], 3)), (0.52, 0.69, 0.174))
loo = {r["left_out"]: f(r["gap_occ"], 3) for r in rows("ecosystems/comparison/leave-one-release-out.csv")}
check("abstract", "gap without 1.0, 3.0, 5.0", (loo["1.0"], loo["3.0"], loo["5.0"]), (0.154, 0.151, 0.097))
gaps = {e: float(E[e]["gap_occ"]) for e in others if E[e]["gap_occ"]}
check("abstract", "largest gap elsewhere", (max(gaps, key=gaps.get), round(max(gaps.values()), 3)), ("pbs-go", 0.019))
check("intro", "modules and removals after curation", (int(P["modules"]) + int(O["modules"]), int(P["exits"]) + int(O["exits"])), (9193, 1955))
check("intro", "return-rate ratio above 20", float(P["return_share"]) / float(O["return_share"]) > 20, True)

T7 = {r["release"]: r for r in rows("analysis/T7-pbjs-release-removals.csv")}
big = [T7[m] for m in ("1.0", "3.0", "5.0")]
check("intro", "5.0: removed, live, percent, for a rule", (T7["5.0"]["removed"], T7["5.0"]["live_day_before"], round(100 * float(T7["5.0"]["share_removed"])), T7["5.0"]["enforcement"]), ("143", "305", 47, "141"))
check("RQ3", "removed at 1.0, 3.0, 5.0", [int(r["removed"]) for r in big], [61, 81, 143])
check("RQ3", "returned at 1.0, 3.0, 5.0", [int(r["came_back"]) for r in big], [34, 48, 71])
sh = [round(100 * int(r["came_back"]) / int(r["removed"])) for r in big]
check("RQ3", "lowest and highest share returned, percent", (min(sh), max(sh)), (50, 59))
late = [r for k, r in T7.items() if k not in ("1.0", "3.0", "5.0") and not k.startswith("12.0")]
check("RQ3", "later majors: removed, returned", (sum(int(r["removed"]) for r in late), sum(int(r["came_back"]) for r in late)), (31, 3))
r12 = next(r for k, r in T7.items() if k.startswith("12.0"))
check("RQ3", "12.0: removed, live, rule, dead", (r12["removed"], r12["live_day_before"], r12["enforcement"], r12["cleanup"]), ("86", "557", "0", "81"))

ev = [r for r in rows("ecosystems/pbjs-reentry-evidence.csv") if r["major_release"] in ("1.0", "3.0", "5.0") and r["exit_class"] in ("project", "enforcement", "cleanup")]
days = [int(r["days"]) for r in ev]
v5 = [r for r in ev if r["major_release"] == "5.0"]
check("intro", "5.0 returns: within 90 days, all, update or restore", (sum(int(r["days"]) <= 90 for r in v5), len(v5), sum(r["return_type"] in ("version_or_compliance", "restore") for r in v5)), (40, 71, 57))
c = Counter(r["return_type"] for r in ev)
check("RQ3", "returns, updates, restores", (len(ev), c["version_or_compliance"], c["restore"]), (153, 98, 15))
check("RQ3", "by a prior committer, by a core committer", (sum(int(r["returning_owner"]) for r in ev), sum(int(r["core_committer"]) for r in ev)), (83, 6))
check("RQ3", "median days to return", st.median(days), 61)
t4 = [r for r in rows("analysis/master-only/T4-reentry.csv") if r["platform"] == "pbjs" and r["exit_class"] == "project"]
within = lambda d: round(100 * sum(r["reentered"] == "1" and int(r["days"]) <= d for r in t4) / len(t4))
check("RQ3", "project removals back within 90 and 365 days, percent", (within(90), within(365)), (33, 46))
asif = {r["window"]: r for r in rows("analysis/T8-permanent-exit.csv") if r["platform"] == "pbjs" and r["years"] == "5"}
main_ = {r["window"]: r for r in rows("analysis/master-only/T8-permanent-exit.csv") if r["platform"] == "pbjs" and r["years"] == "5"}
km = lambda d: next(f(r["survival"], 2) for r in d if r["platform"] == "pbjs" and r["scope"] == "first_spell" and r["years"] == "5")
check("RQ3", "first-exit survival without and with 12.0", (km(rows("analysis/master-only/T3-survival-summary.csv")), km(rows("analysis/T3-survival-summary.csv"))), (0.52, 0.44))
w = "by head"
check("RQ3", "final-exit survival without and with 12.0", (f(main_[w]["survival"], 2), f(asif[w]["survival"], 2)), (0.72, 0.64))

fw = [E["coreboot"], E["u-boot"]]
check("RQ1", "firmware returns, exits", (sum(n(r)[0] for r in fw), sum(n(r)[1] for r in fw)), (10, 936))
check("RQ1", "nine monorepos returns, exits", (sum(n(E[e])[0] for e in NINE), sum(n(E[e])[1] for e in NINE)), (4, 187))
check("RQ1", "Home Assistant returns, exits", n(E["home-assistant"]), (8, 212))
non = {(r["ecosystem"], r["module"]) for r in rows("ecosystems/curated/screen-nonmodules.csv")}
er = [r for r in rows("ecosystems/screen/exit-reasons.csv") if r["ecosystem"] in SCREENED and (r["ecosystem"], r["module"]) not in non]
ret = rows("ecosystems/screen/returns.csv")
v = Counter(r["our_verdict"] for r in ret)
art = {(r["ecosystem"], r["module"], r["exit_date"], r["return_date"]) for r in ret if r["our_verdict"] == "artifact"}
real = [r for r in er if r["reason"] not in ("restructure", "reverted")]
check("method", "keys that are not modules", len(non), 82)
check("method", "screened exits, real removals", (len(er), len(real)), (1571, 1132))
kept = [r for r in real if (r["ecosystem"], r["module"], r["exit_date"], r["return_date"]) not in art]
check("method", "removals after reading the returns", len(kept), 1123)
check("RQ1", "firmware removals for a rule", sum(r["reason"] == "rule_noncompliant" for r in kept if r["ecosystem"] in ("coreboot", "u-boot")), 641)
check("RQ1", "14 returns and a successor: reversals, successor, other, Prebid-like", (v["reversal"], v["successor"], v["real_other"], v["prebid_like"]), (5, 1, 3, 6))
check("RQ2", "ecosystems with a five-year estimate besides Prebid.js", len(gaps), 13)
check("RQ2", "largest upper limit elsewhere", max((float(E[e]["gap_occ_hi"]), e) for e in gaps)[1], "authjs")

act = {}
for r in rows("ecosystems/owner-activity/exits-activity.csv"):
    a = r["days_since_t3"] != "" and int(r["days_since_t3"]) <= 365
    d = act.setdefault(r["ecosystem"], Counter())
    d[a, r["gap_days"] != ""] += 1
pj, oth = act["prebid.js"], sum((d for e, d in act.items() if e != "prebid.js"), Counter())
q = lambda d, a: (d[a, True], d[a, True] + d[a, False])
check("RQ4", "Prebid.js active, inactive", (q(pj, True), q(pj, False)), ((112, 200), (59, 185)))
check("RQ4", "other 16 active, inactive", (q(oth, True), q(oth, False)), ((100, 1035), (46, 1275)))
s = lambda e: round(100 * q(act[e], True)[1] / sum(act[e].values()))
check("RQ4", "share active: OTel, Airbyte, HA, Prebid.js", (s("otel"), s("airbyte"), s("home-assistant"), s("prebid.js")), (99, 77, 73, 52))
pre = [r for r in rows("ecosystems/pbjs-pbs-presence.csv") if r["followup"] == "1"]  # at least a year of follow-up
t = lambda k, val, rs=pre: (sum(r["reentered"] == "1" for r in rs if r[k] == val), sum(r[k] == val for r in rs))
check("RQ4", "same code live, not live", (t("pbs_live", "1"), t("pbs_live", "0")), ((29, 34), (124, 249)))
check("RQ4", "same firm live, not live", (t("pbs_live_firm", "1"), t("pbs_live_firm", "0")), ((35, 42), (118, 241)))
one, few = [r for r in pre if r["firm_codes"] == "1"], [r for r in pre if r["firm_codes"] in ("2", "3")]
check("RQ4", "firms with one code: live, not live", (t("pbs_live", "1", one), t("pbs_live", "0", one)), ((17, 18), (69, 168)))
check("RQ4", "firms with two or three codes: live, not live", (t("pbs_live", "1", few), t("pbs_live", "0", few)), ((9, 13), (50, 71)))
check("app. A", "raw Prebid.js, other 16", (n(RAW["prebid.js"]), n(RAW["other 16"])), ((171, 385), (146, 2310)))
sx = [r for r in rows("ecosystems/screen/screen-exits.csv") if r["ecosystem"] == "prebid.js" and r["exit_commit"] in ("377c4c21f", "2cd86073a", "412277f72") and r["return_date"]]
check("app. A", "raw returns from the three commits", len(sx), 154)
t6 = {r["lens"]: r for r in rows("analysis/master-only/T6-concentration-by-year.csv") if r["platform"] == "pbjs" and r["year"] == "2026"}
check("app. C", "codes, top-4 brands and hosts, percent", (t6["brand_codes"]["units"], round(100 * float(t6["brand_codes"]["top4_share"])), round(100 * float(t6["host_codes"]["top4_share"]))), ("806", 3, 20))
cmp_ = lambda n: rows(f"ecosystems/comparison/{n}.csv")
so = {r["ecosystem"]: r for r in cmp_("script-only-counts")}
t = lambda e, k: (int(so[e][k + "_returned"]), int(so[e][k + "_removals"]))
check("RQ1", "published rules: Prebid.js, other 16", (t("prebid.js", "rules"), t("other 16", "rules")), ((160, 369), (74, 1841)))
dm = {r["ecosystem"]: r for r in cmp_("distinct-modules")}["prebid.js"]
check("RQ1", "Prebid.js adapters removed, returned at least once", (dm["modules_removed"], dm["modules_returned"]), ("275", "135"))
sa = {r["ecosystem"]: r for r in cmp_("status-at-age") if r["years"] == "5"}
g = lambda e: tuple(int(sa[e][k]) for k in ("followed", "never_removed", "out", "back"))
check("RQ2", "Prebid.js at age five: followed, never removed, out, back", g("prebid.js"), (416, 151, 160, 105))
check("RQ2", "other 16 at age five: followed, back", (g("other 16")[0], g("other 16")[3]), (3934, 10))
x = next(r for r in rows("ecosystems/comparison/leave-one-release-out.csv") if r["left_out"] == "none, with 12.0")
check("RQ3", "with 12.0: first, in tree, gap", (f(x["first"], 2), f(x["occ"], 2), f(x["gap_occ"], 3)), (0.44, 0.63, 0.187))
rg = {r["ecosystem"]: f(r["gap_occ"], 3) for (p, e), r in est.items() if p == "raw" and r["gap_occ"] and e not in ("prebid.js", "other 16", "screened 11")}
check("RQ2", "raw gap: Prebid.js, largest elsewhere", (f(RAW["prebid.js"]["gap_occ"], 3), max(rg.values())), (0.170, 0.039))
cam = rows("ecosystems/camel/camel-exits.csv")
check("RQ1", "Camel raw removals, returns, not the same component", (len(cam), sum(bool(r["return_date"]) for r in cam), Counter(r["return_type"] for r in cam if r["return_date"])["artifact"]), (290, 56, 35))
ad = rows("ecosystems/ads-txt/removed-adapters.csv")
a = lambda v: (sum(int(r["returned"]) for r in ad if (int(r["sites_listing_name"]) > 0) == v), sum((int(r["sites_listing_name"]) > 0) == v for r in ad))
check("RQ4", "named in ads.txt, not named", (a(True), a(False)), ((35, 52), (118, 233)))
check("RQ4", "sites read, sites used per release", (len({r["site"] for r in rows("ecosystems/ads-txt/listings.csv")}), sorted({(r["release"], int(r["sites_read"])) for r in ad})), (92, [("1.0", 17), ("3.0", 17), ("5.0", 39)]))
wk = [int(r["days_after_deletion"]) for r in rows("ecosystems/pbjs-return-work.csv") if r["days_after_deletion"] != ""]
check("RQ3", "ports dated: older than the deletion, same day, younger, median", (len(wk), sum(x < 0 for x in wk), sum(x == 0 for x in wk), sum(x > 0 for x in wk), st.median(wk)), (149, 10, 1, 138, 40))
pull = {"1.0": 1936, "3.0": 4580, "5.0": 6999}  # each release's own pull request
early = [r for r in rows("ecosystems/pbjs-return-work.csv") if (r["days_after_deletion"] or "0").startswith("-") or (r["pull_request"] and int(r["pull_request"]) < pull[r["release"]])]
check("RQ3", "returns with public work before the deletion", len(early), 13)
dd = dt.date.fromisoformat
check("RQ3", "median days from first commit to merge", st.median((dd(r["return_date"]) - dd(r["first_commit_date"])).days for r in rows("ecosystems/pbjs-return-work.csv") if r["first_commit_date"]), 12)
nt = rows("ecosystems/notice/notice-signal.csv")
mark = lambda r: "1" in (r["module_notice"], r["project_notice"])
nr = lambda rs: (sum(r["return_date"] != "" for r in rs), len(rs))
check("RQ4", "notice elsewhere: unmarked, marked", (nr([r for r in nt if r["ecosystem"] != "prebid.js" and not mark(r)]), nr([r for r in nt if r["ecosystem"] != "prebid.js" and mark(r)])), ((74, 1970), (15, 250)))
check("RQ4", "marked adapters in the three purges", sum(mark(r) for r in nt if r["ecosystem"] == "prebid.js" and r["source_commit"][:9] in ("377c4c21f", "2cd86073a", "412277f72")), 0)
ub = [r for r in rows("ecosystems/screen/screen-exits.csv") if r["ecosystem"] == "u-boot"]
size = Counter(r["exit_commit"] for r in ub)
big_ub = [r for r in ub if size[r["exit_commit"]] >= 10 and "2019" <= r["exit_date"][:4] <= "2022" and ("u-boot", r["module"]) not in non]
check("RQ4", "U-Boot batch removals 2019 to 2022: merges, returned, removed", (len({r["exit_commit"] for r in big_ub}), nr(big_ub)), (4, (2, 100)))
gp = g("prebid.js")
check("abstract", "at age five, never removed and in the library, percent", (round(100 * gp[1] / gp[0], 1), round(100 * (gp[1] + gp[3]) / gp[0], 1), round(100 * gp[3] / gp[0])), (36.3, 61.5, 25))
vr = [r for r in kept if r["ecosystem"] in NINE and r["reason"] == "rule_noncompliant"]
check("RQ4", "vendor monorepos: removals for a rule, returned", (len(vr), sum(r["return_date"] != "" for r in vr)), (6, 2))
bs = {(r["ecosystem"], r["keys_removed_by_commit"]): r for r in cmp_("batch-size")}
big10 = lambda es: tuple(sum(int(bs[e, k][c]) for e in es for k in ("10-49", "50+") if (e, k) in bs) for c in ("returned", "removals"))
check("RQ4", "commits removing 10 to 49: Prebid.js, other 16", tuple((int(bs[e, "10-49"]["returned"]), int(bs[e, "10-49"]["removals"])) for e in ("prebid.js", "other 16")), ((2, 37), (10, 439)))
check("RQ4", "commits removing 50 or more outside Prebid.js", ("other 16", "50+") in bs, False)
check("RQ4", "Prebid.js outside the three purges", (n(P)[0] - sum(int(r["came_back"]) for r in big), n(P)[1] - sum(int(r["removed"]) for r in big)), (6, 45))
rf = [r for r in rows("ecosystems/restore-cost/pbjs-return-factors.csv") if r["release"] in ("1.0", "3.0", "5.0")]
rr = lambda rs: (sum(r["returned"] == "1" for r in rs), len(rs))
z = lambda r: r["targeted_commit_prior_year"] == "0"
check("RQ4", "purged adapters active, inactive", (rr([r for r in rf if not z(r)]), rr([r for r in rf if z(r)])), ((102, 142), (52, 145)))
check("RQ4", "the same by release", [(rr([r for r in rf if r["release"] == v and not z(r)]), rr([r for r in rf if r["release"] == v and z(r)])) for v in ("1.0", "3.0", "5.0")], [((34, 57), (1, 5)), ((29, 34), (19, 48)), ((39, 51), (32, 92))])
check("RQ4", "purged adapters with none of the three signs", rr([r for r in rf if z(r) and r["pbs_live"] == "0" and r["adstxt_listed"] == "0"]), (39, 120))
rm = [r for r in rows("ecosystems/restore-cost/return-model.csv") if r["model"] == "targeted activity"]
check("RQ4", "Table 8 rows and returns", {(r["n"], r["returned"]) for r in rm}, {("280", "153")})
rc = rows("ecosystems/restore-cost/restore-cost.csv")
grp = {"prebid.js": "p", "coreboot": "f", "u-boot": "f"}
sz = lambda g, lo, hi: (lambda rs: (sum(r["return_date"] != "" for r in rs), len(rs)))([r for r in rc if grp.get(r["ecosystem"], "s") == g and lo <= int(r["removed_lines"] or -1) <= hi])
check("RQ4", "up to 100 lines: Prebid.js, software, firmware", [sz(g, 0, 100) for g in "psf"], [(42, 90), (6, 124), (1, 116)])
check("RQ4", "101 to 200 lines: Prebid.js, software, firmware", [sz(g, 101, 200) for g in "psf"], [(76, 157), (7, 106), (1, 111)])
pr = [r for r in rc if r["ecosystem"] == "prebid.js"]
back = [r for r in pr if r["return_date"]]
check("RQ4", "more than 400 lines: Prebid.js, software, firmware", [sz(g, 401, 10 ** 9) for g in "psf"], [(5, 27), (49, 533), (11, 855)])
pb_ = [r for r in back if r["exit_commit_fp"][:9] in ("377c4c21f", "2cd86073a", "412277f72")]
check("RQ4", "median lines removed; after the purges, lines changed and share nearly identical", (st.median(int(r["removed_lines"]) for r in pr), st.median(int(r["changed_vs_removed"]) for r in pb_), round(sum(int(r["changed_vs_removed"]) <= 0.1 * int(r["removed_lines"]) for r in pb_) / len(pb_), 2)), (154.5, 64.5, 0.22))
aby = g("airbyte")
check("RQ2", "Airbyte never removed: counted percent, modeled; others counted percent", (round(100 * aby[1] / aby[0]), f(E["airbyte"]["first"], 2), round(100 * g("other 16")[1] / g("other 16")[0])), (87, 0.95, 90))
unm = [r for r in nt if r["ecosystem"] == "prebid.js" and not mark(r)]
check("RQ4", "unmarked Prebid.js adapters", nr(unm), (166, 379))
helper = re.compile(r"-(common|parent|maven-plugin|support|api|base|test|tests|itest|testcontainers)$")  # as in camel_summary.py
c4 = [r for r in cam if r["release"] == "camel-4.0.0" and r["exit_type"] == "real" and not helper.search(r["module"])]
c4n = lambda k: (sum(r["return_type"] == "real" for r in c4 if r["deprecated_at_removal"] == k), sum(r["deprecated_at_removal"] == k for r in c4))
check("RQ1", "Camel 4.0: no notice, deprecated first, all", (c4n("no"), c4n("yes"), len(c4)), ((6, 23), (0, 17), 42))
gone = [r for r in c4 if r["return_type"] != "real" or r["return_date"] >= r["release_date"]]
check("RQ1", "Camel 4.0: commits, still absent at the release, of those returned", (len({r["exit_commit"] for r in c4}), len(gone), sum(r["return_type"] == "real" for r in gone)), (37, 38, 2))
c3 = [r for r in cam if r["release"] == "camel-3.0.0" and r["exit_type"] == "real" and not helper.search(r["module"])]
check("RQ1", "Camel 3.0: removed, deprecated first, returned", (len(c3), sum(r["deprecated_at_removal"] == "yes" for r in c3), sum(r["return_type"] == "real" for r in c3)), (49, 42, 0))
fu = {(r["group"], r["days"]): (int(r["returned"]), int(r["removals"])) for r in cmp_("fixed-followup")}
check("abstract", "returns within a year, percent", tuple(round(100 * fu[g_, "365"][0] / fu[g_, "365"][1], 1) for g_ in ("prebid.js", "other 16")), (41.3, 1.6))
idr = {r["rule"][:9]: r for r in cmp_("identity-rules") if r["rule"] != "main"}
new_, succ_ = idr["a return "], idr["a new imp"]
check("RQ1", "new submissions as new modules; newcomers as returns", (new_["returned"], new_["removals"], succ_["returned"], succ_["removals"]), ("127", "330", "46", "1625"))
check("RQ2", "the same at age five, percent", tuple(round(100 * int(new_[k]) / int(new_["followed_to_5"]), 1) for k in ("never_removed", "in_tree")), (37.0, 57.5))
ps = {r["row"]: r for r in cmp_("purge-share")}
check("RQ2", "back at five after a purge, after another commit", (sum(int(r["n"]) for k, r in ps.items() if k.startswith("back") and "another" not in k), int(ps["back at five, last removed by another commit"]["n"])), (104, 1))
tri = lambda k: (int(ps[k]["n"]), f(ps[k]["first"], 2), f(ps[k]["occ"], 2), f(ps[k]["gap"], 3))
check("RQ2", "without the purges; before 5.0; 5.0 or later", (tri("first removal not in a purge")[3], tri("entered before 5.0"), tri("entered on or after 5.0")), (0.005, (381, 0.31, 0.59, 0.276), (349, 0.95, 0.95, 0.0)))
twice = Counter(r["adapter_id"] for r in rows("analysis/master-only/T4-reentry.csv") if r["platform"] == "pbjs" and r["major_release"] in pull)
check("RQ3", "adapters deleted in more than one purge", sum(v_ > 1 for v_ in twice.values()), 37)
rc = {r["rule"]: r for r in rows("ecosystems/rule-compliance/summary.csv")}
ck = lambda k: tuple(int(rc[k][c_]) for c_ in ("met by the merge", "adapters", "deleted, back and meets", "meets a year later"))
check("RQ3", "3.0 functions: met before, of, deleted first, of those meeting it a year later", ck("3.0 dropped functions"), (17, 98, 38, 55))
check("RQ3", "5.0 advertiser domains, the same", ck("5.0 advertiser domains"), (98, 254, 39, 137))
check("RQ3", "5.0 adapters listed by name, the same", ck("5.0 advertiser domains, named in April"), (51, 186, 39, 87))
check("RQ3", "adapters named in April 2021", len(rows("ecosystems/rule-compliance/named-april-2021.csv")), 190)
check("RQ3", "in the tree a year after 3.0 and missing the rule", int(rc["3.0 dropped functions"]["in the tree a year later, misses"]), 0)
r5 = rc["5.0 advertiser domains"]
check("RQ3", "5.0: never deleted and missing the field, of those handing on metadata", (int(r5["kept throughout, misses a year later"]), int(r5["kept, misses, hands on server metadata"])), (26, 5))
print("\nall match" if not bad else f"\n{bad} differ")
sys.exit(bool(bad))
