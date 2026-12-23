"""Shared loaders for the analysis scripts (counts, shares, Kaplan-Meier,
Aalen-Johansen cumulative incidence, Herfindahl index).

Every script reads only files already in the repo: data/events/, data/firms/
and data/analysis/curated/.
"""
import csv
import datetime as dt
import os
from collections import defaultdict
from functools import lru_cache

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
PLATFORMS = ["pbjs", "pbs-go", "pbs-java"]
LABEL = {"pbjs": "Prebid.js", "pbs-go": "Prebid Server (Go)", "pbs-java": "Prebid Server (Java)"}
# Study end per table: the UTC date of the head commit each table was built from.
# (Go head 4b3fd2ac6 is 2026-12-06 local, 2026-12-07 UTC).
END = {"pbjs": dt.date(2026, 12, 20), "pbs-go": dt.date(2026, 12, 7), "pbs-java": dt.date(2026, 12, 17)}

# Exit classes. "project": the Prebid project removed the adapter, split into
# "enforcement" (interface change, rule, not a bidder, the Java GenericBidder conversion) and "cleanup"
# (defunct: unused or dead endpoint). "firm": the firm's own decision (request, merger, rebrand, conversion
# to an alias). "unstated": no reason found. "artifact": not a real exit (a merge reverted within days, a
# port reverted, a file renamed under a new identity); artifacts are counted but kept out of survival
# and re-entry (rules in spells()).
REASON_CLASS = {
    "not_ported_api": "project", "rule_noncompliant": "project", "defunct": "project",
    "not_a_bidder": "project",
    "firm_request": "firm", "merged_same_firm": "firm", "firm_rebrand": "firm",
    "absorbed_as_alias": "firm",
    "unstated": "unstated",
    "reverted": "artifact", "reverted_port": "artifact", "renamed": "artifact",
}
# Classes that compete in the survival estimates, in figure order.
SURV_CLASSES = ["enforcement", "cleanup", "firm", "unstated"]
MAJOR_PBJS = {"2017-12-07": "1.0", "2019-12-11": "3.0", "2020-07-23": "4.0", "2021-06-10": "5.0",
              "2022-06-08": "7.0", "2023-06-14": "8.0", "2024-06-13": "9.0", "2025-07-01": "10.0",
              "2026-03-12": "11.0"}


# The release-reason table keys these Java adapters by yaml name; the event table uses BIDDER_NAME.
D_RENAMED_IDS = {("pbs-java", "zeta-global-ssp"): "zeta_global_ssp"}


def path(*p):
    return os.path.join(ROOT, *p)


def rows(*p):
    with open(path(*p), newline="") as f:
        return list(csv.DictReader(f))


def write(rows_, *p, fields=None):
    os.makedirs(os.path.dirname(path(*p)), exist_ok=True)
    fields = fields or list(rows_[0].keys())
    with open(path(*p), "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields, lineterminator="\n")
        w.writeheader()
        w.writerows(rows_)


def d(s):
    return dt.date.fromisoformat(s[:10])


# "As if Prebid 12 had merged": the removals on the unmerged
# prebid-12.0 branch (data/events/pbjs-pending-prebid12.csv) are added to the Prebid.js table,
# dated at the table's head, with reasons from data/analysis/curated/pbjs-prebid12-exit-reasons.csv.
# The aliases those modules hosted go with them, as they do on the branch (none is re-declared there).
# The as-if run is the main run; AS_IF_P12=0 gives the master-only
# variant in data/analysis/master-only/.
AS_IF_P12 = os.environ.get("AS_IF_P12", "1") != "0"
OUT = ("data", "analysis") if AS_IF_P12 else ("data", "analysis", "master-only")
if AS_IF_P12:
    MAJOR_PBJS[END["pbjs"].isoformat()] = "12.0 (as if)"


@lru_cache(maxsize=None)
def _events(p):
    ev = rows("data", "events", f"{p}-events.csv")
    if p == "pbjs" and AS_IF_P12:
        for r in rows("data", "events", "pbjs-pending-prebid12.csv"):
            ev.append({**r, "date": END["pbjs"].isoformat(), "method": "as-if-merged",
                       "note": "prebid-12.0 removal dated as if merged at the table head"})
    return tuple(ev)


def events(p):
    return list(_events(p))


def adapters(p):
    return rows("data", "events", f"{p}-adapters.csv")


def exit_reasons():
    """(platform, adapter_id, exit_date) -> (reason, class, detail, source)."""
    out = {}
    for r in rows("data", "analysis", "curated", "pbjs-major-release-exit-reasons.csv"):
        out[("pbjs", r["adapter_id"], r["exit_date"])] = (r["reason"], r["reason_detail"], "curated/pbjs-major-release-exit-reasons.csv")
    for r in rows("data", "analysis", "curated", "pbjs-other-exit-reasons.csv"):
        out[("pbjs", r["adapter_id"], r["exit_date"])] = (r["reason"], r["reason_detail"], "curated/pbjs-other-exit-reasons.csv")
    if AS_IF_P12:
        for r in rows("data", "analysis", "curated", "pbjs-prebid12-exit-reasons.csv"):
            out[("pbjs", r["adapter_id"], END["pbjs"].isoformat())] = (r["reason"], r["reason_detail"], "curated/pbjs-prebid12-exit-reasons.csv")
    for r in rows("data", "analysis", "curated", "pbs-exit-reasons.csv"):
        p = {"go": "pbs-go", "java": "pbs-java"}.get(r["server"], r["server"])
        a = D_RENAMED_IDS.get((p, r["adapter_id"]), r["adapter_id"])
        out[(p, a, r["exit_date"])] = (r["reason"], r["reason_detail"], "curated/pbs-exit-reasons.csv")
    return out


def classify(reason, detail):
    # Java's 2024-05-07 GenericBidder conversion (#2828) was a core change by the maintainers,
    # not the firms' choice: project, although its reason code is absorbed_as_alias.
    if reason == "absorbed_as_alias" and "GenericBidder" in detail:
        return "project"
    return REASON_CLASS.get(reason, "unstated")


def project_subclass(reason, cls):
    """enforcement versus cleanup within the project class."""
    if cls != "project":
        return ""
    return "cleanup" if reason == "defunct" else "enforcement"


def surv_class(reason, cls):
    """The class used in survival: enforcement, cleanup, firm, unstated, or artifact."""
    return project_subclass(reason, cls) or cls


def exits(p, reasons=None):
    """Every exit row (delete events) of platform p with reason and class."""
    reasons = reasons if reasons is not None else exit_reasons()
    out = []
    for e in events(p):
        if e["event"] != "delete":
            continue
        key = (p, e["adapter_id"], e["date"])
        reason, detail, src = reasons.get(key, ("", "", ""))
        cls = classify(reason, detail) if reason else "unstated"
        out.append({**e, "reason": reason or "unmatched", "exit_class": cls,
                    "project_subclass": project_subclass(reason, cls), "survival_class": surv_class(reason, cls),
                    "reason_detail": detail, "reason_source": src,
                    "major_release": MAJOR_PBJS.get(e["date"], "") if p == "pbjs" else ""})
    return out


def spells(p):
    """Presence spells per adapter identity from add/delete rows:
    list of (adapter_id, start, end or None, exit row or None, spell number).
    Artifacts: a spell ended by a reverted merge or a reverted port is dropped, and the spells
    after it are renumbered, so a later real entry is the first spell; a spell ended by a rename under a
    new identity is kept but censored at the rename (exit row kept, survival_class "artifact")."""
    ex = {(x["adapter_id"], x["date"], x["commit"]): x for x in exits(p)}
    open_ = {}
    out = []
    # a same-day exit and re-entry (note "re-entry; last exit <same date>") can be listed add first in the
    # table (Prebid.js xhb, 2021-05-20); for spells the delete goes first
    order = sorted(events(p), key=lambda e: (e["date"], e["event"] == "add" and e["note"].endswith("last exit " + e["date"])))
    for e in order:
        a = e["adapter_id"]
        if e["event"] == "add":
            if a in open_:
                continue
            open_[a] = e["date"]
        elif e["event"] == "delete" and a in open_:
            start = open_.pop(a)
            x = ex.get((a, e["date"], e["commit"]))
            if x and x["reason"] in ("reverted", "reverted_port"):
                continue
            out.append((a, start, e["date"], x, len([s for s in out if s[0] == a]) + 1))
    for a, start in open_.items():
        out.append((a, start, None, None, len([s for s in out if s[0] == a]) + 1))
    return out


def is_exit(spell):
    """True when the spell ends in a real exit (not censored at the table end or at a rename)."""
    return spell[2] is not None and not (spell[3] and spell[3]["survival_class"] == "artifact")


def firm_map():
    return {r["code"]: r for r in rows("data", "firms", "code-firm-map.csv")}


def parent_timeline():
    t = defaultdict(list)
    for r in rows("data", "firms", "code-parent-timeline.csv"):
        t[r["code"]].append(r)
    return t


def parent_at(timeline, code, day):
    for r in timeline.get(code, []):
        if r["valid_from"] <= day and (not r["valid_to"] or day < r["valid_to"]):
            return r["ultimate_parent_id"] or r["firm_id"]
    return None


def live_units(p, day):
    """Live units of platform p at the end of `day` (ISO string), by replaying the event rows.
    Returns (modules, aliases): modules = {adapter_id: current primary code}; aliases = set of
    (alias code, host adapter_id)."""
    mods, als = {}, set()
    # as in spells(): an add listed before the same-day delete it follows is replayed after it
    order = sorted(events(p), key=lambda e: (e["date"], e["event"] == "add" and e["note"].endswith("last exit " + e["date"])))
    for e in order:
        if e["date"] > day:
            break
        ev, a, n = e["event"], e["adapter_id"], e["name"].lower()
        if ev in ("add", "rename"):
            mods[a] = n
        elif ev == "delete":
            mods.pop(a, None)
            if e.get("method") == "as-if-merged":
                als -= {x for x in als if x[1] == a}
        elif ev == "alias_add":
            als.add((n, a))
        elif ev == "alias_delete":
            als.discard((n, a))
    return mods, als
