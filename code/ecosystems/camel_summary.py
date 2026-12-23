"""Camel summary tables: counts, returns by type, per-release contrast with Prebid.js,
deprecation lead times, survival with the 20-module floor, and direct status at age five.
Usage: camel_summary.py   (run from the repo root; writes data/ecosystems/camel/summary.md)
"""
import csv, collections, datetime as dt, re, statistics as st
D = dt.date.fromisoformat
ex = list(csv.DictReader(open("data/ecosystems/camel/camel-exits.csv")))
mo = list(csv.DictReader(open("data/ecosystems/camel/camel-modules.csv")))
HELPER = re.compile(r"-(common|parent|maven-plugin|support|api|base|test|tests|itest|testcontainers)$")
helpers = sorted(m["module"] for m in mo if HELPER.search(m["module"]))
mo = [m for m in mo if not HELPER.search(m["module"])]
ex = [e for e in ex if not HELPER.search(e["module"])]
real = [e for e in ex if e["exit_type"] == "real"]
head = D(mo[0]["head_date"])
out = ["# Apache Camel components", "",
       "Built by code/ecosystems/camel_events.py, camel_release.py, camel_deprecation.py and camel_summary.py; hand labels in data/ecosystems/curated/camel-exit-labels.csv. Branch main, first parent, head %s, UTC dates. Helper modules left out by name (%d keys: %s)." % (head, len(helpers), ", ".join(helpers)), ""]
rt = collections.Counter(e["return_type"] for e in real if e["return_date"])
out += ["## Counts", "",
        f"- Components ever: {len(mo)}; live at head: {sum(m['live_at_head'] == '1' for m in mo)}.",
        f"- Removals: {len(ex)} ({len({e['module'] for e in ex})} distinct components). Artifacts (moves, renames, splits, reverts): {len(ex) - len(real)}.",
        f"- Real exits: {len(real)} ({len({e['module'] for e in real})} distinct components).",
        f"- Real exits followed by the same key coming back: {sum(1 for e in real if e['return_date'])}: real return {rt['real']}, successor (new implementation under the old name) {rt['successor']}, artifact (move, same-day re-add) {rt['artifact']}.",
        f"- Reasons for real exits: " + ", ".join(f"{k} {v}" for k, v in collections.Counter(e['reason'] for e in real).most_common()) + ".", ""]
def grp(e):
    if e["release"] in ("camel-3.0.0", "camel-4.0.0"): return e["release"][6:-2]
    return "other"
out += ["## Real exits by release group", "",
        "| group | real exits | deprecated before removal | median lead, days | real return | successor | real-return share |", "|---|---|---|---|---|---|---|"]
for g in ("3.0", "4.0", "other"):
    es = [e for e in real if grp(e) == g]
    dep = sum(e["deprecated_at_removal"] == "yes" for e in es); known = sum(e["deprecated_at_removal"] in ("yes", "no") for e in es)
    lead = [int(e["lead_days"]) for e in es if e["lead_days"]]
    rr = sum(e["return_type"] == "real" for e in es); sc = sum(e["return_type"] == "successor" for e in es)
    out.append(f"| {g} | {len(es)} | {dep} of {known} | {st.median(lead) if lead else 'n/a'} (n={len(lead)}) | {rr} | {sc} | {rr / len(es):.2f} |")
r40 = [e for e in real if grp(e) == "4.0"]
for lab, sel in (("4.0, not deprecated (cut for Jakarta EE or Java 17)", lambda e: e["deprecated_at_removal"] == "no"), ("4.0, deprecated first", lambda e: e["deprecated_at_removal"] == "yes")):
    es = [e for e in r40 if sel(e)]; out.append(f"| {lab} | {len(es)} | | | {sum(e['return_type'] == 'real' for e in es)} | {sum(e['return_type'] == 'successor' for e in es)} | {sum(e['return_type'] == 'real' for e in es) / max(1, len(es)):.2f} |")
pb = collections.defaultdict(lambda: [0, 0])
for r in csv.DictReader(open("data/ecosystems/pbjs-pbs-presence.csv")):
    if r["followup"] == "1" and r["major_release"] in ("1.0", "3.0", "5.0"): pb[r["major_release"]][0] += 1; pb[r["major_release"]][1] += r["reentered"] == "1"
out += ["", "Prebid.js project removals at its batch releases (data/ecosystems/pbjs-pbs-presence.csv, any return by head): " + "; ".join(f"{k}: {v[1]} of {v[0]} ({v[1] / v[0]:.2f})" for k, v in sorted(pb.items())) + ".", ""]
out += ["## Every real return", "", "| component | removed | release | deprecated | back | days | what brought it back |", "|---|---|---|---|---|---|---|"]
for e in real:
    if e["return_type"] == "real":
        out.append(f"| {e['module']} | {e['exit_date']} | {e['release']} | {e['deprecated_at_removal']} | {e['return_date']} | {(D(e['return_date']) - D(e['exit_date'])).days} | {e['note']} |")
# survival: artifacts dropped (censor at the artifact when no real return); only real returns bridge
byk = collections.defaultdict(list); cens = {}
for e in ex:
    if e["exit_type"] != "real":
        if e["return_type"] not in ("artifact",) or not e["return_date"]: cens.setdefault(e["module"], e["exit_date"])
        continue
    byk[e["module"]].append(e)
def km(s, h):
    v = 1.0
    for t in sorted({t for t, x in s if x}):
        if t > h: break
        n = sum(1 for u, _ in s if u >= t); d = sum(1 for u, x in s if u == t and x); v *= 1 - d / n
    return v
naive, perm, byhead = [], [], []; at5 = [0, 0]
for m in mo:
    k = m["module"]; t0 = D(m["entry_date"]); end = min(head, D(cens[k])) if k in cens else head
    es = sorted((e for e in byk.get(k, []) if D(e["exit_date"]) < end), key=lambda e: e["exit_date"])
    yrs = lambda d: (d - t0).days / 365.25
    naive.append((yrs(D(es[0]["exit_date"])), 1) if es else (yrs(end), 0))
    p = next((e for e in es if not (e["return_type"] == "real" and (D(e["return_date"]) - D(e["exit_date"])).days <= 365)), None)
    perm.append((yrs(D(p["exit_date"])), 1 if (end - D(p["exit_date"])).days >= 365 else 0) if p else (yrs(end), 0))
    hd = next((e for e in es if e["return_type"] != "real"), None)
    byhead.append((yrs(D(hd["exit_date"])), 1) if hd else (yrs(end), 0))
    if yrs(end) >= 5 or es:
        a5 = t0 + dt.timedelta(days=round(5 * 365.25))
        if a5 <= end:
            at5[0] += 1
            gone = any(D(e["exit_date"]) <= a5 and not (e["return_type"] == "real" and D(e["return_date"]) <= a5) for e in es)
            at5[1] += not gone
atrisk = lambda h: sum(1 for t, _ in naive if t >= h)
f = lambda v, h: f"{v:.3f}" if atrisk(h) >= 20 else "n/a"
out += ["", "## Survival", "", "Kaplan-Meier from first entry to first real exit. Artifacts are not exits (a key ended by a move or rename is censored there). Permanent exit: no real return within 365 days. By head: no real return before the head date. Successor returns do not bridge an exit.", "",
        "| horizon | at risk | naive | permanent (365 d) | gap | never returned by head | gap by head |", "|---|---|---|---|---|---|---|"]
for h in (2, 5, 10):
    n, p, b = km(naive, h), km(perm, h), km(byhead, h)
    out.append(f"| {h}y | {atrisk(h)} | {f(n, h)} | {f(p, h)} | {f(p - n, h)} | {f(b, h)} | {f(b - n, h)} |")
out += ["", f"Direct status at age five (components observed to age five): {at5[1]} of {at5[0]} were in the tree at age five ({at5[1] / at5[0]:.2f})."]
open("data/ecosystems/camel/summary.md", "w").write("\n".join(out) + "\n")
print("\n".join(out))
