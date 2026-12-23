"""Survival, occupation and return statistics for the comparison paper, with intervals.

Two populations. "raw": screen keys, all 17 ecosystems, no curation. "curated": identities with
artifacts bridged or censored (Prebid.js master only, Prebid Server Go, OpenTelemetry, Telegraf, Home
Assistant) and the 11 screened ecosystems with restructures, reverts, non-modules and the artifacts
found by reading the returns (returns.csv, our_verdict) left out. Apache Camel has its own tables
(data/ecosystems/camel/): helper modules, moves, renames and reverted additions are out of its curated
population. In every ecosystem outside Prebid.js a different implementation under an old name (successor)
is a module of its own, not a return. robustness.py applies the same rule to Prebid.js as a check.

Every module is a history of in-tree intervals on an age axis, and three quantities are estimated:
  first   Kaplan-Meier survival to the first exit
  head    Kaplan-Meier survival to an exit not reversed by the head date
  occ     Aalen-Johansen probability of being in the tree at a given age, from a three-state model:
          never removed -> out -> back -> out. The never-removed state has the risk sets of "first", so
          its probability is the Kaplan-Meier curve and occ - first is the probability of being back,
          which cannot be negative.
and two gaps, occ - first and head - first. head - first has no such floor. Intervals: cluster bootstrap, 2,000 draws, percentile.
A cluster is the set of modules whose first exit falls in the same commit; a module with no exit is
its own cluster. A module keeps its later exits when its cluster is drawn.

Writes data/ecosystems/comparison/{estimates,curves,leave-one-release-out}.csv
Usage: python3 code/ecosystems/comparison_stats.py
"""
import csv, datetime as dt, os, re, sys
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor

import numpy as np

os.environ["AS_IF_P12"] = "0"
ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
sys.path.insert(0, os.path.join(ROOT, "code", "analysis"))
import common as C  # noqa: E402

OUT = os.path.join(ROOT, "data", "ecosystems", "comparison")
B, SEED, FLOOR, YEAR = 2000, 20261221, 20, 365.25
SCREENED = ["activemerchant", "superset", "authjs", "segment", "rudderstack", "n8n", "airbyte",
            "llamaindex", "langchain", "coreboot", "u-boot"]
D = C.d


def history(start, exits, end, entry=0, key=""):
    """exits: sorted [(exit date, return date or None, commit)]. Ages in days from start.
    Events of one module on one day are kept in order by half a day, so that a module removed and
    returned on the same day is at risk of returning."""
    iv, t, ex = [], entry, []
    for x, r, c in exits:
        a = (x - start).days
        if ex and a <= t:
            a = t + 0.5
        iv.append((t, a, True))
        b = None if r is None else max((r - start).days, a + 0.5)
        ex.append((a, b, c))
        if b is None:
            t = None
            break
        t = b
    if t is not None:
        iv.append((t, (end - start).days, False))
    return {"key": key, "iv": iv, "ex": ex, "end": (end - start).days, "entry": entry, "last": end}


def raw(eco):
    ex = defaultdict(list)
    for e in C.rows("data", "ecosystems", "screen", "screen-exits.csv"):
        if e["ecosystem"] == eco:
            ex[e["module"]].append(e)
    out = []
    for m in C.rows("data", "ecosystems", "screen", "screen-modules.csv"):
        if m["ecosystem"] == eco:
            xs = sorted(ex[m["module"]], key=lambda e: e["exit_date"])
            out.append(history(D(m["entry_date"]), [(D(e["exit_date"]), D(e["return_date"]) if e["return_date"] else None,
                       e["exit_commit"]) for e in xs], D(m["head_date"]), key=m["module"]))
    return out


def curated_screened(eco):
    drop = {(r["module"], r["source_commit"]) for r in C.rows("data", "ecosystems", "screen", "exit-reasons.csv")
            if r["ecosystem"] == eco and r["reason"] in ("restructure", "reverted")}
    # returns.csv names an exit by its first-parent or its source commit
    art = {(r["module"], r["exit_date"], r["exit_commit"][:7]) for r in C.rows("data", "ecosystems", "screen", "returns.csv")
           if r["ecosystem"] == eco and r["our_verdict"] == "artifact"}
    # a different implementation under the old name is a module of its own, as in Camel
    succ = {(r["module"], r["exit_date"]) for r in C.rows("data", "ecosystems", "screen", "returns.csv")
            if r["ecosystem"] == eco and r["our_verdict"] == "successor"}
    non = {r["module"] for r in C.rows("data", "ecosystems", "curated", "screen-nonmodules.csv") if r["ecosystem"] == eco}
    ex, cens = defaultdict(list), {}
    for e in C.rows("data", "ecosystems", "screen", "screen-exits.csv"):
        if e["ecosystem"] != eco or e["module"] in non:
            continue
        if (e["module"], e["source_commit"] or e["exit_commit"]) in drop or \
                any((e["module"], e["exit_date"], e[c][:7]) in art for c in ("exit_commit", "source_commit")):
            if not e["return_date"]:
                cens[e["module"]] = min(cens.get(e["module"], "9"), e["exit_date"])
            continue
        ex[e["module"]].append(e)
    out = []
    for m in C.rows("data", "ecosystems", "screen", "screen-modules.csv"):
        k = m["module"]
        if m["ecosystem"] != eco or k in non:
            continue
        end = D(min(m["head_date"], cens.get(k, "9")))
        xs = [e for e in sorted(ex[k], key=lambda e: e["exit_date"]) if D(e["exit_date"]) < end or k not in cens]
        start, h = D(m["entry_date"]), []
        for e in xs:
            back = D(e["return_date"]) if e["return_date"] else None
            if (k, e["exit_date"]) in succ:
                out.append(history(start, h + [(D(e["exit_date"]), None, e["exit_commit"])], end, key=k))
                start, h = back, []
                continue
            h.append((D(e["exit_date"]), back, e["exit_commit"]))
        out.append(history(start, h, end, key=k))
    return out


def curated_prebid(p):
    by = defaultdict(list)
    for s in C.spells(p):
        by[s[0]].append(s)
    out = []
    for a, sp in by.items():
        end, xs = C.END[p], []
        for i, s in enumerate(sp):
            if s[2] is None:
                break
            if not C.is_exit(s):
                end = D(s[2])
                break
            xs.append((D(s[2]), D(sp[i + 1][1]) if i + 1 < len(sp) else None, s[3]["commit"] if s[3] else s[2]))
        out.append(history(D(sp[0][1]), xs, end, key=a))
    return out


CAMEL_HELPER = re.compile(r"-(common|parent|maven-plugin|support|api|base|test|tests|itest|testcontainers)$")  # as in camel_summary.py


def camel(curated):
    ex = defaultdict(list)
    for e in C.rows("data", "ecosystems", "camel", "camel-exits.csv"):
        ex[e["module"]].append(e)
    out = []
    for m in C.rows("data", "ecosystems", "camel", "camel-modules.csv"):
        k, end, xs = m["module"], D(m["head_date"]), []
        if curated and CAMEL_HELPER.search(k):
            continue
        start = D(m["entry_date"])
        for e in sorted(ex[k], key=lambda e: e["exit_date"]):
            back = D(e["return_date"]) if e["return_date"] else None
            if curated and e["return_type"] == "successor":  # another module under the old name: its own history
                gone = D(e["exit_date"])
                out.append(history(start, xs + [(gone, None, e["exit_commit"])], end, key=k) if e["exit_type"] == "real"
                           else history(start, xs, gone, key=k))
                start, xs = back, []
                continue
            if curated and e["exit_type"] != "real":
                if back:
                    continue
                end = D(e["exit_date"])
                break
            if curated and e["return_type"] == "artifact":  # a stray file under the old path, not a component
                back = None
            xs.append((D(e["exit_date"]), back, e["exit_commit"]))
            if back is None:
                break
        out.append(history(start, xs, end, key=k))
    return out


ECO_END = {"otel-contrib": dt.date(2026, 12, 19), "telegraf": dt.date(2026, 12, 15), "home-assistant": dt.date(2026, 12, 20)}


def curated_deep(p):
    art = {(r["adapter_id"], r["exit_date"]) for r in C.rows("data", "ecosystems", "exits-classified.csv")
           if r["platform"] == p and r["exit_class"] == "artifact"}
    birth = {}
    if p == "home-assistant":  # age counts from the first appearance in the pre-2019 layout
        birth = {r["adapter_id"]: r["birth_date"] for r in C.rows("data", "ecosystems", "home-assistant-birth.csv")}
    by = defaultdict(list)
    for e in C.rows("data", "ecosystems", f"{p}-events.csv"):
        if e["event"] in ("add", "delete"):
            by[e["adapter_id"]].append(e)
    out = []
    for a, es in by.items():
        first = es[0]["date"]
        start = min(first, birth.get(a) or first)
        end, xs = ECO_END[p], []
        for i, e in enumerate(es):
            if e["event"] != "delete":
                continue
            r = next((x["date"] for x in es[i + 1:] if x["event"] == "add"), None)
            if (a, e["date"]) in art:
                if r:
                    continue
                end = D(e["date"])
                break
            xs.append((D(e["date"]), D(r) if r else None, e["commit"]))
        out.append(history(D(start), xs, end, (D(first) - D(start)).days, a))
    return out


class Design:
    """Per-module risk and event indicators on the grid of event ages, so a bootstrap draw is a
    matrix product with the vector of module weights."""

    def __init__(self, hs):
        self.hs = hs
        n = len(hs)
        first, head, occ = [], [], []
        for h in hs:
            f = h["ex"][0] if h["ex"] else None
            first.append((h["entry"], f[0] if f else h["end"], bool(f)))
            last = next((x for x in h["ex"] if x[1] is None), None)
            head.append((h["entry"], last[0] if last else h["end"], bool(last)))
        self.km = {"first": self._km(first), "head": self._km(head)}
        ts = sorted({t for h in hs for a, r, _ in h["ex"] for t in (a, r) if t is not None})
        self.t = np.array(ts, float)
        # at risk: never removed, back, out; events: first exit, later exit, return
        YN, YB, Y0, XN, XB, R = (np.zeros((n, len(ts))) for _ in range(6))
        pos = {t: i for i, t in enumerate(ts)}
        for i, h in enumerate(hs):
            for k, (a, b, _) in enumerate(h["iv"]):
                if k == 0:  # same risk set as the Kaplan-Meier curve to the first exit
                    YN[i] = (self.t >= a) & (self.t <= b)
                else:
                    YB[i] += (self.t > a) & (self.t <= b)
            for k, (a, r, _) in enumerate(h["ex"]):
                (XB if k else XN)[i, pos[a]] += 1
                Y0[i] += (self.t > a) & (self.t <= (r if r is not None else h["end"]))
                if r is not None:
                    R[i, pos[r]] += 1
        self.occ = (YN, YB, Y0, XN, XB, R)
        cl = {}
        self.c = np.array([cl.setdefault(h["ex"][0][2] if h["ex"] else ("m", i), len(cl)) for i, h in enumerate(hs)])
        self.nc = len(cl)

    @staticmethod
    def _km(s):
        ts = np.array(sorted({t for _, t, ev in s if ev}), float)
        e, x, ev = (np.array(v, float) for v in zip(*s))
        Y = ((e[:, None] <= ts) & (x[:, None] >= ts)).astype(float)
        return ts, Y, ((x[:, None] == ts) & (ev[:, None] > 0)).astype(float)

    def curve_km(self, which, W):
        ts, Y, E = self.km[which]
        n, d = W @ Y, W @ E
        return ts, np.cumprod(1 - np.divide(d, n, out=np.zeros_like(d), where=n > 0), axis=1)

    def curve_occ(self, W):
        YN, YB, Y0, XN, XB, R = (W @ M for M in self.occ)
        hn, hb, hr = (np.divide(e, y, out=np.zeros_like(e), where=y > 0) for e, y in ((XN, YN), (XB, YB), (R, Y0)))
        never, back = np.ones(W.shape[0]), np.zeros(W.shape[0])
        out = np.empty_like(XN)
        for j in range(XN.shape[1]):
            gone = 1 - never - back
            never, back = never * (1 - hn[:, j]), back * (1 - hb[:, j]) + gone * hr[:, j]
            out[:, j] = never + back
        return self.t, out

    def curves(self, W):
        return {"first": self.curve_km("first", W), "head": self.curve_km("head", W), "occ": self.curve_occ(W)}

    def boot(self, rng, b):
        W = np.empty((b, len(self.hs)))
        for i in range(b):
            W[i] = np.bincount(rng.integers(0, self.nc, self.nc), minlength=self.nc)[self.c]
        return W

    def at_risk(self, years):
        return sum(1 for h in self.hs if h["entry"] <= years * YEAR
                   and (h["ex"][0][0] if h["ex"] else h["end"]) >= years * YEAR)


def at(curve, years):
    ts, S = curve
    j = np.searchsorted(ts, years * YEAR, side="right") - 1
    return S[:, j] if j >= 0 else np.ones(S.shape[0])


def pct(x):
    return np.percentile(x, [2.5, 97.5])


def summarize(args):
    pop, eco, hs = args
    des = Design(hs)
    one = des.curves(np.ones((1, len(hs))))
    ex = np.array([len(h["ex"]) for h in hs], float)
    rt = np.array([sum(1 for x in h["ex"] if x[1] is not None) for h in hs], float)
    rng = np.random.default_rng(SEED)
    bc, br = [], []
    for _ in range(B // 250):
        W = des.boot(rng, 250)
        cv = des.curves(W)
        bc.append({(k, y): at(cv[k], y) for k in cv for y in (2, 5)})
        nx = W @ ex
        br.append((W @ rt)[nx > 0] / nx[nx > 0])
    bt = {k: np.concatenate([b[k] for b in bc]) for k in bc[0]}
    rb = pct(np.concatenate(br))
    rows = []
    for y in (2, 5):
        n = des.at_risk(y)
        r = dict(population=pop, ecosystem=eco, years=y, modules=len(hs), exits=int(ex.sum()), returned=int(rt.sum()),
                 return_share=round(rt.sum() / ex.sum(), 4), return_lo=round(rb[0], 4), return_hi=round(rb[1], 4),
                 exit_clusters=len({h["ex"][0][2] for h in hs if h["ex"]}), at_risk=n)
        if n >= FLOOR:
            v = {k: float(at(one[k], y)[0]) for k in one}
            for k in ("first", "head", "occ"):
                lo, hi = pct(bt[(k, y)])
                r.update({k: round(v[k], 6), k + "_lo": round(lo, 6), k + "_hi": round(hi, 6)})
            for g in ("occ", "head"):
                lo, hi = pct(bt[(g, y)] - bt[("first", y)])
                r.update({f"gap_{g}": round(v[g] - v["first"], 6), f"gap_{g}_lo": round(lo, 6), f"gap_{g}_hi": round(hi, 6)})
        rows.append(r)
    curves = []
    if eco in ("prebid.js", "other 16"):
        W = des.boot(np.random.default_rng(SEED), B)
        cv = des.curves(W)
        for k in one:
            for m in range(0, 97):
                lo, hi = pct(at(cv[k], m / 12))
                curves.append(dict(population=pop, ecosystem=eco, curve=k, months=m, value=round(float(at(one[k], m / 12)[0]), 4),
                                   lo=round(lo, 6), hi=round(hi, 6)))
    return rows, curves


def write(name, rows):
    os.makedirs(OUT, exist_ok=True)
    fields = list(dict.fromkeys(k for r in rows for k in r))
    with open(os.path.join(OUT, name), "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields, lineterminator="\n")
        w.writeheader()
        w.writerows(rows)


def main():
    ecos = list(dict.fromkeys(m["ecosystem"] for m in C.rows("data", "ecosystems", "screen", "screen-modules.csv")))
    R = {e: raw(e) for e in ecos}
    R["camel"] = camel(False)
    U = {"prebid.js": curated_prebid("pbjs"), "pbs-go": curated_prebid("pbs-go"), "otel": curated_deep("otel-contrib"),
         "telegraf": curated_deep("telegraf"), "home-assistant": curated_deep("home-assistant")}
    U.update({e: curated_screened(e) for e in SCREENED})
    U["camel"] = camel(True)
    ecos.append("camel")
    jobs = []
    for pop, P in (("raw", R), ("curated", U)):
        jobs += [(pop, e, P[e]) for e in ecos]
        jobs.append((pop, "other 16", [h for e in ecos if e != "prebid.js" for h in P[e]]))
        jobs.append((pop, "screened 11", [h for e in SCREENED for h in P[e]]))
    with ProcessPoolExecutor(max_workers=os.cpu_count()) as pool:
        res = list(pool.map(summarize, jobs))
    write("estimates.csv", [r for a, _ in res for r in a])
    write("curves.csv", [c for _, b in res for c in b])
    # leave one release out: drop the modules whose first exit is that release's commit
    loo = []
    for rel, day in (("none", None), ("1.0", "2017-12-07"), ("3.0", "2019-12-11"), ("5.0", "2021-06-10")):
        com = {e["commit"] for e in C.events("pbjs") if e["event"] == "delete" and e["date"] == day}
        hs = [h for h in U["prebid.js"] if not (h["ex"] and h["ex"][0][2] in com)]
        d_ = Design(hs)
        one = d_.curves(np.ones((1, len(hs))))
        f, h_, o = (float(at(one[k], 5)[0]) for k in ("first", "head", "occ"))
        loo.append(dict(left_out=rel, modules=len(hs), first=round(f, 6), head=round(h_, 6), occ=round(o, 6),
                        gap_occ=round(o - f, 6), gap_head=round(h_ - f, 6)))
    # the 12.0 branch counted as if it had merged: its removals become exits with no return
    p12 = {(r["adapter_id"], r["exit_date"]) for r in C.rows("data", "analysis", "T4-reentry.csv")
           if r["platform"] == "pbjs" and r["major_release"].startswith("12.0") and r["exit_class"] != "artifact"}
    day12 = {k: D(x) for k, x in p12}
    hs = []
    for h in U["prebid.js"]:
        if h["key"] in day12:
            assert h["iv"][-1][2] is False, h["key"]
            a = h["end"] - (C.END["pbjs"] - day12[h["key"]]).days
            h = dict(h, iv=h["iv"][:-1] + [(h["iv"][-1][0], a, True)], ex=h["ex"] + [(a, None, "12.0")])
        hs.append(h)
    one = Design(hs).curves(np.ones((1, len(hs))))
    f, h_, o = (float(at(one[k], 5)[0]) for k in ("first", "head", "occ"))
    loo.append(dict(left_out="none, with 12.0", modules=len(hs), first=round(f, 6), head=round(h_, 6), occ=round(o, 6),
                    gap_occ=round(o - f, 6), gap_head=round(h_ - f, 6)))
    write("leave-one-release-out.csv", loo)


if __name__ == "__main__":
    main()
