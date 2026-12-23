#!/usr/bin/env python3
"""Build the analysis tables from the event tables and the firm map.

Usage (from the repo root): python3 code/analysis/tables.py
Writes data/analysis/*.csv and data/analysis/summary.md. Deterministic; no network, no git.

Measures:
  T1 entry and exit per year, with year-end stocks
  T2 exits by class and reason
  T3 survival of adapter identities: Kaplan-Meier, and cumulative incidence by exit class
     (Aalen-Johansen, classes compete); first spells and all spells
  T4 re-entry after exit: share and time to re-entry (1 - Kaplan-Meier, censored at the table end)
  T5 alias growth: live alias codes per year-end, largest host families
  T6 concentration per year-end, by brand (firm_id), by code host (host firm) and, as a
     sensitivity, by ultimate parent: firms, top-1/4/10 share, Herfindahl index
  T8 time to permanent exit per identity: an exit followed by a return within a window is bridged;
     Kaplan-Meier with Greenwood 95% intervals and cumulative incidence by the class of the exit that
     ended presence
  T9 removal share by age band at each large Prebid.js release (the direct test of age dependence)
"""
import math
import datetime as dt
import statistics
import sys
from collections import Counter, defaultdict

sys.path.insert(0, __import__("os").path.dirname(__file__))
import common as C  # noqa: E402

OUT = C.OUT
YEARS = list(range(2015, 2027))


def year_end(p, y):
    """Year-end date for year y; the last year ends at the table's head date."""
    e = dt.date(y, 12, 31)
    return min(e, C.END[p]).isoformat()


# ---------------------------------------------------------------- T1 / T2
def t1_t2():
    t1, t2 = [], []
    for p in C.PLATFORMS:
        ev = C.events(p)
        ex = C.exits(p)
        cls = {(x["adapter_id"], x["date"], x["commit"]): x for x in ex}
        first = {}
        for e in ev:
            if e["event"] == "add" and e["adapter_id"] not in first:
                first[e["adapter_id"]] = e["date"]
        for y in YEARS:
            ys = str(y)
            if ys < min(e["date"] for e in ev)[:4]:
                continue
            adds = [e for e in ev if e["event"] == "add" and e["date"][:4] == ys]
            new = sum(1 for e in adds if first[e["adapter_id"]] == e["date"] and not e["note"].startswith("re-entry"))
            dels = [cls[(e["adapter_id"], e["date"], e["commit"])] for e in ev
                    if e["event"] == "delete" and e["date"][:4] == ys]
            c = Counter(x["survival_class"] for x in dels)
            mods, als = C.live_units(p, year_end(p, y))
            t1.append({
                "platform": p, "year": y, "new_entries": new, "re_entries": len(adds) - new,
                "exits": len(dels), "exits_enforcement": c["enforcement"], "exits_cleanup": c["cleanup"],
                "exits_firm": c["firm"], "exits_unstated": c["unstated"], "exits_artifact": c["artifact"],
                "exits_absorbed": sum(1 for x in dels if x["alias_of"]),
                "exits_in_major_release": sum(1 for x in dels if x["major_release"]),
                "renames": sum(1 for e in ev if e["event"] == "rename" and e["date"][:4] == ys),
                "alias_adds": sum(1 for e in ev if e["event"] == "alias_add" and e["date"][:4] == ys),
                "alias_deletes": sum(1 for e in ev if e["event"] == "alias_delete" and e["date"][:4] == ys),
                "modules_at_year_end": len(mods), "aliases_at_year_end": len(als),
                "live_codes_at_year_end": len(set(mods.values()) | {a for a, _ in als}),
                "year_end": year_end(p, y),
            })
        rc = Counter((x["exit_class"], x["survival_class"], x["reason"]) for x in ex)
        for (k, sc, r), n in sorted(rc.items()):
            t2.append({"platform": p, "exit_class": k, "survival_class": sc, "reason": r, "exits": n,
                       "in_major_release": sum(1 for x in ex if x["exit_class"] == k and x["reason"] == r and x["major_release"])})
    C.write(t1, *OUT, "T1-entry-exit-by-year.csv")
    C.write(t2, *OUT, "T2-exits-by-class.csv")
    ex_all = []
    for p in C.PLATFORMS:
        for x in C.exits(p):
            ex_all.append({k: x[k] for k in ("platform", "adapter_id", "name", "date", "commit", "pr", "alias_of")}
                          | {k: x[k] for k in ("reason", "exit_class", "survival_class", "major_release", "reason_source", "reason_detail")})
    C.write(ex_all, *OUT, "exits-classified.csv")
    return t1, t2


# ---------------------------------------------------------------- T3 survival
def km(times):
    """times: list of (duration_days, event 0/1). Returns [(t, S)] at each event time."""
    times = sorted(times)
    n = len(times)
    s, out, i = 1.0, [(0, 1.0)], 0
    while i < len(times):
        t = times[i][0]
        d = sum(1 for tt, e in times if tt == t and e)
        m = sum(1 for tt, _ in times if tt == t)
        if d:
            s *= 1 - d / n
            out.append((t, s))
        n -= m
        i += m
    return out


def aalen_johansen(times, classes):
    """times: list of (duration_days, cls or None). Cumulative incidence per class."""
    times = sorted(times, key=lambda x: x[0])
    n = len(times)
    s, cif = 1.0, {k: 0.0 for k in classes}
    out = [(0, dict(cif))]
    i = 0
    while i < len(times):
        t = times[i][0]
        grp = [c for tt, c in times if tt == t]
        dk = Counter(c for c in grp if c)
        if dk:
            for k in classes:
                cif[k] += s * dk[k] / n
            s *= 1 - sum(dk.values()) / n
            out.append((t, dict(cif)))
        n -= len(grp)
        i += len(grp)
    return out


def at(curve, t):
    v = curve[0][1]
    for tt, s in curve:
        if tt <= t:
            v = s
        else:
            break
    return v


def t3():
    km_rows, cif_rows, summ = [], [], []
    classes = C.SURV_CLASSES
    for p in C.PLATFORMS:
        end = C.END[p]
        sp = C.spells(p)
        for scope in ("first_spell", "all_spells"):
            use = [s for s in sp if scope == "all_spells" or s[4] == 1]
            data, data_c = [], []
            for sp_ in use:
                a, start, stop, exrow, k = sp_
                t = ((C.d(stop) if stop else end) - C.d(start)).days
                ev_ = C.is_exit(sp_)
                data.append((t, 1 if ev_ else 0))
                data_c.append((t, (exrow["survival_class"] if exrow else "unstated") if ev_ else None))
            k1 = km(data)
            aj = aalen_johansen(data_c, classes)
            tmax = max(t for t, _ in data)  # carry the last value to the longest follow-up
            if k1[-1][0] < tmax:
                k1.append((tmax, k1[-1][1]))
            if aj[-1][0] < tmax:
                aj.append((tmax, dict(aj[-1][1])))
            for t, s in k1:
                km_rows.append({"platform": p, "scope": scope, "days": t, "survival": round(s, 5)})
            for t, c in aj:
                cif_rows.append({"platform": p, "scope": scope, "days": t,
                                 **{f"cif_{k}": round(c[k], 5) for k in classes}})
            for yrs in (1, 2, 3, 5, 8):
                c = at(aj, 365.25 * yrs)
                summ.append({"platform": p, "scope": scope, "years": yrs, "n": len(data),
                             "at_risk": sum(1 for t, _ in data if t >= 365.25 * yrs),
                             "survival": round(at(k1, 365.25 * yrs), 5),
                             **{f"cif_{k}": round(c[k], 5) for k in classes}})
    C.write(km_rows, *OUT, "T3-km.csv")
    C.write(cif_rows, *OUT, "T3-cif.csv")
    C.write(summ, *OUT, "T3-survival-summary.csv")
    return summ


def km_ci(times):
    """Kaplan-Meier with Greenwood log-log 95% intervals: [(t, S, lo, hi)] at each event time."""
    times = sorted(times)
    n = len(times)
    s, v, out, i = 1.0, 0.0, [(0, 1.0, 1.0, 1.0)], 0
    while i < len(times):
        t = times[i][0]
        d = sum(1 for tt, e in times if tt == t and e)
        m = sum(1 for tt, _ in times if tt == t)
        if d:
            s *= 1 - d / n
            v += d / (n * (n - d)) if n > d else 0.0
            if 0 < s < 1:
                se = math.sqrt(v) / abs(math.log(s))
                lo, hi = s ** math.exp(1.96 * se), s ** math.exp(-1.96 * se)
            else:
                lo = hi = s
            out.append((t, s, lo, hi))
        n -= m
        i += m
    return out


def at4(curve, t):
    v = curve[0]
    for row in curve:
        if row[0] <= t:
            v = row
        else:
            break
    return v


WINDOWS = [("first exit", 0), ("90 days", 90), ("365 days", 365), ("by head", None)]


def permanent_times(p, window):
    """Per identity: (days from first add, class of the exit that ended presence or None if censored).
    window 0 is the naive first exit. An exit followed by a return within `window` days is bridged.
    window None: an exit counts if the identity never returned by the head. With a finite window, an
    exit with no return and less than `window` days of follow-up is censored at the exit (outcome not
    yet known). A spell ended by a rename is censored there."""
    end = C.END[p]
    by_id = defaultdict(list)
    for sp_ in C.spells(p):
        by_id[sp_[0]].append(sp_)
    out = []
    for a, sp_ in by_id.items():
        start = C.d(sp_[0][1])
        res = None
        for i, s_ in enumerate(sp_):
            if s_[2] is None:
                res = ((end - start).days, None)
                break
            if not C.is_exit(s_):  # rename: censored
                res = ((C.d(s_[2]) - start).days, None)
                break
            t_exit = C.d(s_[2])
            cls = s_[3]["survival_class"] if s_[3] else "unstated"
            nxt = sp_[i + 1] if i + 1 < len(sp_) else None
            if window == 0:
                res = ((t_exit - start).days, cls)
                break
            if nxt is not None:
                gap = (C.d(nxt[1]) - t_exit).days
                if window is None or gap <= window:
                    continue
                res = ((t_exit - start).days, cls)
                break
            if window is None or (end - t_exit).days >= window:
                res = ((t_exit - start).days, cls)
            else:
                res = ((t_exit - start).days, None)
            break
        out.append(res)
    return out


def t8():
    rows_, curves = [], []
    for p in C.PLATFORMS:
        for wname, w in WINDOWS:
            data = permanent_times(p, w)
            k = km_ci([(t, 1 if c else 0) for t, c in data])
            aj = aalen_johansen(data, C.SURV_CLASSES)
            for t, s, lo, hi in k:
                curves.append({"platform": p, "window": wname, "days": t, "survival": round(s, 5),
                               "lo95": round(lo, 5), "hi95": round(hi, 5)})
            for yrs in (1, 2, 3, 5, 8):
                _, s, lo, hi = at4(k, 365.25 * yrs)
                c = at(aj, 365.25 * yrs)
                rows_.append({"platform": p, "window": wname, "years": yrs, "identities": len(data),
                              "events": sum(1 for _, c_ in data if c_),
                              "at_risk": sum(1 for t, _ in data if t >= 365.25 * yrs),
                              "survival": round(s, 5), "lo95": round(lo, 5), "hi95": round(hi, 5),
                              **{f"cif_{k_}": round(c[k_], 5) for k_ in C.SURV_CLASSES}})
    C.write(rows_, *OUT, "T8-permanent-exit.csv")
    C.write(curves, *OUT, "T8-permanent-exit-km.csv")
    return rows_


BANDS = [(0, 1, "under 1 year"), (1, 2, "1 to 2 years"), (2, 3, "2 to 3 years"), (3, 5, "3 to 5 years"),
         (5, 8, "5 to 8 years"), (8, 99, "8 years or more")]


def t9():
    """For each Prebid.js release that removed 20 or more adapters: live adapters the day before by age
    of their current spell, and how many the release removed, all real exits and project exits."""
    sp_ = C.spells("pbjs")
    rows_ = []
    for day, rel in sorted(C.MAJOR_PBJS.items()):
        ex = [x for x in C.exits("pbjs") if x["date"] == day and x["survival_class"] != "artifact"]
        if len(ex) < 20:
            continue
        removed = {x["adapter_id"]: x for x in ex}
        live = [s for s in sp_ if s[1] < day and (s[2] is None or s[2] >= day)]
        for lo, hi, lab in BANDS:
            band = [s for s in live if lo <= (C.d(day) - C.d(s[1])).days / 365.25 < hi]
            rem = [s for s in band if s[2] == day and s[0] in removed]
            proj = [s for s in rem if removed[s[0]]["exit_class"] == "project"]
            rows_.append({"release": rel, "date": day, "age_band": lab, "live": len(band), "removed": len(rem),
                          "removed_by_project": len(proj),
                          "share_removed": round(len(rem) / len(band), 3) if band else ""})
    C.write(rows_, *OUT, "T9-pbjs-removal-by-age.csv")
    return rows_


def t10():
    """Prebid Server 2.0 (September 2023): the server removals for its major release, one pull request
    per adapter, merged within four days. Live adapters the day before and removals in the window."""
    rows_ = []
    for p in ("pbs-go", "pbs-java"):
        lo, hi = "2023-09-26", "2023-09-29"
        prev = (C.d(lo) - dt.timedelta(days=1)).isoformat()
        mods, _ = C.live_units(p, prev)
        ex = [x for x in C.exits(p) if lo <= x["date"] <= hi and x["survival_class"] != "artifact"]
        c = Counter(x["survival_class"] for x in ex)
        rows_.append({"platform": p, "window": f"{lo} to {hi}", "live_day_before": len(mods), "removed": len(ex),
                      "share_removed": round(len(ex) / len(mods), 5), "commits": len({x["commit"] for x in ex}),
                      "days": len({x["date"] for x in ex}), **{k: c[k] for k in C.SURV_CLASSES}})
    C.write(rows_, *OUT, "T10-pbs-2-removals.csv")
    return rows_


# ---------------------------------------------------------------- T4 re-entry
def t4():
    rows, summ = [], []
    for p in C.PLATFORMS:
        end = C.END[p]
        # A return is the start of the next retained spell of the same identity (C.spells drops spells
        # ended by a reverted merge or port), so an add that was itself reverted is not a return, and
        # each add closes at most one gap (Prebid.js adspirit, Java zeta_global_ssp).
        add_ev = {}
        for e in C.events(p):
            if e["event"] == "add":
                add_ev.setdefault((e["adapter_id"], e["date"]), []).append(e)
        by_id = defaultdict(list)
        for sp_ in C.spells(p):
            by_id[sp_[0]].append(sp_)

        def next_spell(x):
            sp_ = by_id[x["adapter_id"]]
            for i, s_ in enumerate(sp_):
                if s_[2] == x["date"] and s_[3] is not None and s_[3]["commit"] == x["commit"]:
                    return sp_[i + 1] if i + 1 < len(sp_) else None
            # the exit ended a dropped (reverted) spell: the next retained spell starting later
            later = [s_ for s_ in sp_ if s_[1] > x["date"]]
            return later[0] if later else None

        for x in C.exits(p):
            ns = next_spell(x)
            r = None
            if ns:
                cands = add_ev[(x["adapter_id"], ns[1])]
                r = cands[-1]  # the add that opens the retained spell is the last add of that day
            rows.append({"platform": p, "adapter_id": x["adapter_id"], "exit_date": x["date"],
                         "exit_class": x["exit_class"], "survival_class": x["survival_class"], "reason": x["reason"],
                         "major_release": x["major_release"],
                         "reentered": 1 if r else 0, "reentry_date": r["date"] if r else "",
                         "reentry_commit": r["commit"] if r else "", "reentry_pr": r["pr"] if r else "",
                         "days": ((C.d(r["date"]) if r else end) - C.d(x["date"])).days})
        # artifacts are kept in T4-reentry.csv for the record but left out of every group
        groups = [("all", lambda z: True), ("project", lambda z: z["exit_class"] == "project")]
        groups += [(k, (lambda k: lambda z: z["survival_class"] == k)(k)) for k in C.SURV_CLASSES]
        if p == "pbjs":
            # a release dated at the table head (12.0 as if) has no follow-up and gets no group
            for rel in sorted({v for k, v in C.MAJOR_PBJS.items() if k < C.END["pbjs"].isoformat()},
                              key=lambda v: float(v.split()[0])):
                groups.append((f"release {rel}", (lambda rel: lambda z: z["major_release"] == rel)(rel)))
            groups.append(("outside major releases", lambda z: not z["major_release"]))
        for g, f in groups:
            sub = [z for z in rows if z["platform"] == p and z["survival_class"] != "artifact" and f(z)]
            if not sub:
                continue
            k1 = km([(z["days"], z["reentered"]) for z in sub])
            dd = sorted(z["days"] for z in sub if z["reentered"])
            summ.append({"platform": p, "group": g, "exits": len(sub),
                         "exits_before_head": sum(1 for z in sub if z["exit_date"] < end.isoformat()),
                         "reentered": len(dd),
                         "share_reentered": round(len(dd) / len(sub), 3),
                         "median_days_to_reentry_among_reentered": statistics.median(dd) if dd else "",
                         "cum_reentry_90d": round(1 - at(k1, 90), 3), "cum_reentry_365d": round(1 - at(k1, 365), 3),
                         "cum_reentry_3y": round(1 - at(k1, 1096), 3)})
    C.write(rows, *OUT, "T4-reentry.csv")
    C.write(summ, *OUT, "T4-reentry-summary.csv")
    return summ


# ---------------------------------------------------------------- T5 aliases
def t5(fm):
    rows, fam = [], []
    vend, _, _ = library_hosts()
    for p in C.PLATFORMS:
        for y in YEARS:
            if p != "pbjs" and y < 2017:
                continue
            mods, als = C.live_units(p, year_end(p, y))
            hosts = Counter(h for _, h in als)
            # white-label host: a host whose own brand differs from most of the codes it hosts
            other = Counter()
            for a, h in als:
                if fm[a]["firm_id"] != fm[h]["firm_id"]:
                    other[h] += 1
            top = sorted(hosts.items(), key=lambda kv: (-kv[1], kv[0]))[:10]
            rows.append({"platform": p, "year": y, "modules": len(mods), "aliases": len(als),
                         "alias_share_of_units": round(len(als) / (len(als) + len(mods)), 3) if mods else "",
                         "hosts_with_aliases": len(hosts),
                         "aliases_of_another_brand": sum(other.values()),
                         "top1_host": top[0][0] if top else "", "top1_host_aliases": top[0][1] if top else 0,
                         "top5_hosts_share_of_aliases": round(sum(n for _, n in top[:5]) / len(als), 3) if als else "",
                         # Prebid.js only: modules whose bids are built by a vendor library
                         "modules_built_by_vendor_library": sum(1 for a in mods if (y, a) in vend) if p == "pbjs" else "",
                         "of_another_brand": sum(1 for a, c in mods.items() if (y, a) in vend and vend[(y, a)][0] != fm[c]["firm_id"]) if p == "pbjs" else ""})
            if y in (2018, 2020, 2022, 2024, 2026):
                for h, n in top:
                    fam.append({"platform": p, "year": y, "host": h, "host_firm": fm[h]["firm_id"], "aliases": n,
                                "of_another_brand": other[h]})
    C.write(rows, *OUT, "T5-aliases-by-year.csv")
    C.write(fam, *OUT, "T5-top-alias-hosts.csv")
    return rows


# ---------------------------------------------------------------- T6 concentration
def conc(counter):
    tot = sum(counter.values())
    if not tot:
        return {}
    v = sorted(counter.values(), reverse=True)
    top = min(counter.items(), key=lambda kv: (-kv[1], kv[0]))  # ties broken by firm_id
    return {"units": tot, "firms": len(counter), "top1_share": round(v[0] / tot, 4),
            "top4_share": round(sum(v[:4]) / tot, 4), "top10_share": round(sum(v[:10]) / tot, 4),
            "hhi": round(sum((x / tot * 100) ** 2 for x in v), 1),
            "firms_with_one_unit": sum(1 for x in v if x == 1),
            "top_firm": top[0], "top_firm_units": top[1],
            "firms_tied_at_top": sum(1 for x in v if x == v[0])}


def library_hosts():
    """(year, adapter_id) -> (vendor host firm, library) from data/analysis/pbjs-library-imports.csv,
    and the same for libraries not named after a firm (sensitivity). A module is hosted by a library
    when it imports from it a function that builds the request, parses the response or builds the
    spec (core = 1). When several qualify, the library with the most importers that year wins."""
    kind = {r["library"]: r for r in C.rows("data", "analysis", "curated", "pbjs-libraries.csv")}
    imp = [r for r in C.rows("data", "analysis", "pbjs-library-imports.csv") if r["core"] == "1"]
    n = Counter((r["year"], r["library"]) for r in imp)
    vend, unowned, ever = {}, {}, {}
    for r in sorted(imp, key=lambda r: (-n[(r["year"], r["library"])], r["library"])):
        k = kind.get(r["library"], {}).get("kind")
        key = (int(r["year"]), r["adapter_id"])
        if k == "vendor":
            vend.setdefault(key, (kind[r["library"]]["firm_id"], r["library"]))
            ever.setdefault(r["adapter_id"], {})[int(r["year"])] = (kind[r["library"]]["firm_id"], r["library"])
        elif k == "shared_unowned":
            unowned.setdefault(key, ("library:" + r["library"], r["library"]))
    # back-dated: before the first year a vendor library is seen building a module, the module is given
    # that first host, because the libraries (2024 on) mostly gathered code that was already cloned;
    # from that year on the observed imports apply
    backdated = {a: (min(yrs), yrs[min(yrs)]) for a, yrs in ever.items()}
    return vend, unowned, backdated


def t6(fm, tl):
    rows, heads = [], []
    vend, unowned, backdated = library_hosts()
    for y in YEARS:
        pooled = defaultdict(Counter)
        for p in C.PLATFORMS:
            if p != "pbjs" and y < 2017:
                continue
            day = year_end(p, y)
            mods, als = C.live_units(p, day)
            lens = defaultdict(Counter)
            # host of a module: the vendor library that builds its bids (Prebid.js only), else itself;
            # an alias takes its host module's host
            host = {a: (vend.get((y, a), (fm[code]["firm_id"],))[0] if p == "pbjs" else fm[code]["firm_id"])
                    for a, code in mods.items()}
            host_b = {}
            for a, code in mods.items():
                if p == "pbjs" and a in backdated and y < backdated[a][0]:
                    host_b[a] = backdated[a][1][0]
                else:
                    host_b[a] = host[a]
            host_u = {a: (vend.get((y, a)) or unowned.get((y, a)) or (host[a],))[0] if p == "pbjs" else host[a]
                      for a in mods}
            for a, code in mods.items():
                b = fm[code]["firm_id"]
                lens["brand_modules"][b] += 1
                lens["brand_codes"][b] += 1
                lens["host_codes"][host[a]] += 1
                lens["host_codes_alias_only"][b] += 1
                lens["host_codes_backdated"][host_b[a]] += 1
                lens["host_codes_with_unowned_libraries"][host_u[a]] += 1
                lens["parent_codes"][C.parent_at(tl, code, day) or b] += 1
            for code, h in als:
                b = fm[code]["firm_id"]
                hf = fm[mods.get(h, h)]["firm_id"]
                lens["brand_codes"][b] += 1
                lens["host_codes"][host.get(h, hf)] += 1
                lens["host_codes_alias_only"][hf] += 1
                lens["host_codes_backdated"][host_b.get(h, hf)] += 1
                lens["host_codes_with_unowned_libraries"][host_u.get(h, hf)] += 1
                lens["parent_codes"][C.parent_at(tl, code, day) or b] += 1
            for ln, cnt in lens.items():
                pooled[ln].update(cnt)
                rows.append({"platform": p, "lens": ln, "year": y, "date": day, **conc(cnt)})
                if y == 2026:
                    for f, n in sorted(cnt.items(), key=lambda kv: (-kv[1], kv[0]))[:15]:
                        heads.append({"platform": p, "lens": ln, "firm_id": f, "units": n,
                                      "share": round(n / sum(cnt.values()), 4)})
        for ln, cnt in pooled.items():
            rows.append({"platform": "all", "lens": ln, "year": y, "date": f"{y}-12-31" if y < 2026 else "head", **conc(cnt)})
            if y == 2026:
                for f, n in sorted(cnt.items(), key=lambda kv: (-kv[1], kv[0]))[:15]:
                    heads.append({"platform": "all", "lens": ln, "firm_id": f, "units": n,
                                  "share": round(n / sum(cnt.values()), 4)})
    names = {r["firm_id"]: r["firm_name"] for r in C.rows("data", "firms", "firms.csv")}
    for r in heads:
        r["firm_name"] = names.get(r["firm_id"], r["firm_id"])
    for r in rows:
        r["top_firm_name"] = names.get(r.get("top_firm", ""), r.get("top_firm", ""))
    C.write(rows, *OUT, "T6-concentration-by-year.csv")
    C.write(heads, *OUT, "T6-top-firms-at-head.csv")
    return rows, heads


def t7():
    """Prebid.js release removals: adapters live the day before each major-release commit, removed by it,
    and how many of those came back (as of the head)."""
    rows_ = []
    t4 = {(r["adapter_id"], r["exit_date"]): r for r in C.rows(*OUT, "T4-reentry.csv") if r["platform"] == "pbjs"}
    for day, rel in sorted(C.MAJOR_PBJS.items()):
        prev = (C.d(day) - dt.timedelta(days=1)).isoformat()
        mods, _ = C.live_units("pbjs", prev)
        ex = [x for x in C.exits("pbjs") if x["date"] == day]
        real = [x for x in ex if x["survival_class"] != "artifact"]
        back = [t4[(x["adapter_id"], day)] for x in real if t4[(x["adapter_id"], day)]["reentered"] == "1"]
        c = Counter(x["survival_class"] for x in ex)
        rows_.append({"release": rel, "date": day, "live_day_before": len(mods), "removed": len(real),
                      "share_removed": round(len(real) / len(mods), 3),
                      **{k: c[k] for k in C.SURV_CLASSES + ["artifact"]},
                      # removals dated at the table head (the as-if Prebid 12 row) have had no time to come back
                      "came_back": len(back) if day < C.END["pbjs"].isoformat() else "",
                      "share_came_back": round(len(back) / len(real), 3) if real and day < C.END["pbjs"].isoformat() else "",
                      "median_days_to_return": statistics.median(int(b["days"]) for b in back) if back else ""})
    C.write(rows_, *OUT, "T7-pbjs-release-removals.csv")
    return rows_


def main():
    fm = C.firm_map()
    tl = C.parent_timeline()
    t1, t2 = t1_t2()
    s3 = t3()
    s4 = t4()
    a5 = t5(fm)
    c6, h6 = t6(fm, tl)
    t7()
    t8()
    t9()
    t10()
    print("tables written to " + "/".join(OUT) + "/")


if __name__ == "__main__":
    main()
