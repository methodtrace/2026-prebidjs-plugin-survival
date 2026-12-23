"""Tables for the notice split: return share by module-level and project-wide notice,
by ecosystem, by batch size of the removing commit, and for the batch releases.
Usage: notice_summary.py   (run from the repo root; reads data/ecosystems/notice/notice-signal.csv)
"""
import csv, collections, statistics as st
rows = list(csv.DictReader(open("data/ecosystems/notice/notice-signal.csv")))
camel = {(r["module"].lower().replace("-", "_"), r["exit_date"]): r["release"] for r in csv.DictReader(open("data/ecosystems/camel/camel-exits-raw.csv"))}
PBJS = {"377c4c21f": "1.0", "2cd86073a": "3.0", "412277f72": "5.0"}
ret = lambda r: r["return_date"] != ""
def cell(rs):
    n = len(rs); k = sum(ret(r) for r in rs)
    return f"{k}/{n}" + (f" ({k / n:.2f})" if n >= 10 else (" (small)" if n else ""))
def med(rs, f):
    v = [int(r[f]) for r in rs if r[f] != ""]; return f"{st.median(v):.0f}" if v else "n/a"
out = ["# Notice before removal and returns, 17 ecosystems", "",
       "Built by code/ecosystems/notice_signal.py and notice_summary.py. Script-only: no hand labels. Population: screen exits (16 ecosystems) and Camel raw exits, minus non-module keys and minus exits whose key is back within one day (moves). A return is the same key back by the head. Marks are read in the removing commit's parent only. Shares are printed for cells of 10 or more; smaller cells are marked small.", "",
       "- module notice: the head (first 40 lines) of the module's own docs or metadata says deprecated or obsolete, or its MAINTAINERS status is Obsolete.",
       "- project notice: a changelog, upgrade guide or release-notes file names the module on or next to a line saying deprecated or will be removed.", "",
       "## By ecosystem", "", "| ecosystem | exits | module notice: returned | no module notice: returned | project notice: returned | no project notice: returned | any notice: returned | no notice: returned | median days of module notice |", "|---|---|---|---|---|---|---|---|---|"]
by = collections.defaultdict(list)
for r in rows: by[r["ecosystem"]].append(r)
order = ["prebid.js", "pbs-go", "camel", "otel", "telegraf", "home-assistant", "activemerchant", "superset", "authjs", "segment", "rudderstack", "n8n", "airbyte", "llamaindex", "langchain", "coreboot", "u-boot"]
anyn = lambda r: r["module_notice"] == "1" or r["project_notice"] == "1"
for e in order + ["ALL other than Prebid.js"]:
    rs = by[e] if e in by else [r for r in rows if r["ecosystem"] != "prebid.js"]
    out.append(f"| {e} | {len(rs)} | {cell([r for r in rs if r['module_notice'] == '1'])} | {cell([r for r in rs if r['module_notice'] != '1'])} | "
               f"{cell([r for r in rs if r['project_notice'] == '1'])} | {cell([r for r in rs if r['project_notice'] != '1'])} | "
               f"{cell([r for r in rs if anyn(r)])} | {cell([r for r in rs if not anyn(r)])} | {med([r for r in rs if r['module_notice'] == '1'], 'module_days')} |")
out += ["", "## By size of the removing commit (10 or more modules removed together = batch)", "",
        "| group | batch, notice | batch, no notice | single, notice | single, no notice |", "|---|---|---|---|---|"]
B = lambda r: int(r["same_commit_exits"] or 1) >= 10
for lab, sel in (("Prebid.js", lambda r: r["ecosystem"] == "prebid.js"), ("firmware (coreboot, U-Boot)", lambda r: r["ecosystem"] in ("coreboot", "u-boot")),
                 ("Camel", lambda r: r["ecosystem"] == "camel"), ("other software (13)", lambda r: r["ecosystem"] not in ("prebid.js", "coreboot", "u-boot", "camel"))):
    rs = [r for r in rows if sel(r)]
    out.append(f"| {lab} | {cell([r for r in rs if B(r) and anyn(r)])} | {cell([r for r in rs if B(r) and not anyn(r)])} | {cell([r for r in rs if not B(r) and anyn(r)])} | {cell([r for r in rs if not B(r) and not anyn(r)])} |")
out += ["", "## Batch releases", "", "| release | exits | module notice | project notice | returned with any notice | returned with no notice |", "|---|---|---|---|---|---|"]
def rel(r):
    if r["ecosystem"] == "prebid.js": return "Prebid.js " + PBJS.get(r["source_commit"][:9], "") if r["source_commit"][:9] in PBJS else ""
    if r["ecosystem"] == "camel":
        v = camel.get((r["module"], r["exit_date"]), ""); return "Camel " + v[6:-2] if v in ("camel-3.0.0", "camel-4.0.0") else ""
    return ""
G = collections.defaultdict(list)
for r in rows:
    g = rel(r)
    if g: G[g].append(r)
for g in sorted(G):
    rs = G[g]
    out.append(f"| {g} | {len(rs)} | {sum(r['module_notice'] == '1' for r in rs)} | {sum(r['project_notice'] == '1' for r in rs)} | {cell([r for r in rs if anyn(r)])} | {cell([r for r in rs if not anyn(r)])} |")
open("data/ecosystems/notice/summary.md", "w").write("\n".join(out) + "\n")
print("\n".join(out))
