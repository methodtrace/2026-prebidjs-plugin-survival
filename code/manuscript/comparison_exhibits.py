"""Tables, figures and number macros for paper/ from the data tables.

Reads data/ecosystems/comparison/ (comparison_stats.py), data/analysis/ and the Prebid.js return evidence.
Writes paper/tables.tex and figures/fig-{dots,curves,gaps}.pdf.
Usage: python3 code/manuscript/comparison_exhibits.py
"""
import csv, datetime as dt, os, re, statistics
from collections import Counter

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
OUT = os.path.join(ROOT, "paper")
NAME = {"prebid.js": "Prebid.js", "pbs-go": "Prebid Server (Go)", "otel": "OpenTelemetry", "telegraf": "Telegraf",
        "home-assistant": "Home Assistant", "activemerchant": "ActiveMerchant", "superset": "Superset", "authjs": "Auth.js",
        "segment": "Segment", "rudderstack": "RudderStack", "n8n": "n8n", "airbyte": "Airbyte", "llamaindex": "LlamaIndex",
        "langchain": "LangChain", "camel": "Apache Camel", "coreboot": "coreboot", "u-boot": "U-Boot", "other 16": "Other 16 pooled"}
BLUE, ORANGE, AQUA, INK, INK2, GRID = "#257de0", "#f47230", "#00b894", "#191919", "#666666", "#e6e6e6"
plt.rcParams.update({"font.size": 9, "axes.edgecolor": INK2, "axes.labelcolor": INK, "xtick.color": INK2, "ytick.color": INK2,
                     "grid.color": GRID, "grid.linewidth": 0.6, "axes.spines.top": False, "axes.spines.right": False,
                     "legend.frameon": False, "lines.linewidth": 1.8, "font.family": "DejaVu Sans", "pdf.fonttype": 42})


def rows(*p):
    with open(os.path.join(ROOT, *p), newline="") as f:
        return list(csv.DictReader(f))


EST = {(r["population"], r["ecosystem"]): r for r in rows("data", "ecosystems", "comparison", "estimates.csv") if r["years"] == "5"}


def num(x, k=2):
    v = f"{float(x):.{k}f}"
    return v[1:] if float(v) == 0 and v[0] == "-" else v.replace("-", "$-$")


def iv(r, g, k=3):
    return f"[{num(r[g + '_lo'], k)}, {num(r[g + '_hi'], k)}]"


def eco_table(pop):
    out = []
    for e, name in NAME.items():
        r = EST[(pop, e)]
        if e == "other 16":
            out.append(r"\midrule")
        c = [name, f"{int(r['modules']):,}", f"{int(r['exits']):,}", f"{int(r['returned']):,}",
             f"{100 * int(r['returned']) / int(r['exits']):.1f}"]
        if r["first"]:
            c += [f"{num(r['first'])} [{num(r['first_lo'])}, {num(r['first_hi'])}]", num(r["occ"]), num(r["gap_occ"], 3) + " " + iv(r, "gap_occ"), num(r["gap_head"], 3)]
        else:
            c += ["n/a"] * 4
        out.append(" & ".join(c) + r" \\")
    return "\n".join(out)


def script_table():
    """Return share with no labels, with the published rules only, and curated."""
    r = {x["ecosystem"]: x for x in rows("data", "ecosystems", "comparison", "script-only-counts.csv")}
    out = []
    for e, name in NAME.items():
        if e == "other 16":
            out.append(r"\midrule")
        x = r[e]
        c = [name]
        for k in ("all", "rules", "curated"):
            n, b = int(x[k + "_removals"]), int(x[k + "_returned"])
            c += [f"{n:,}", str(b), f"{100 * b / n:.1f}"]
        out.append(" & ".join(c) + r" \\")
    return "\n".join(out)


def cohort_table():
    out = []
    for r in rows("data", "ecosystems", "comparison", "prebid-entry-cohorts.csv"):
        if r["years"] == "5":
            n = int(r["followed"])
            out.append(" & ".join([r["entered"][0].upper() + r["entered"][1:], str(n)] + [f"{r[k]} ({100 * int(r[k]) / n:.0f}\\%)" for k in ("never_removed", "back", "out")]) + r" \\")
    return "\n".join(out)


def check_table():
    """Return share within a year of the removal, and by whether the module was removed for a rule."""
    fu = {(r["group"], r["days"]): r for r in rows("data", "ecosystems", "comparison", "fixed-followup.csv")}
    by = {(r["group"], r["removed_for"]): r for r in rows("data", "ecosystems", "comparison", "return-by-reason.csv")}
    out = []
    for g, lab in (("prebid.js", "\\pjs{}"), ("other software", "Other software, 14 projects"), ("firmware", "Firmware, 2 projects"), ("other 16", "Other 16")):
        if g == "other 16":
            out.append(r"\midrule")
        c = [f"{r['returned']} of {int(r['removals']):,} ({100 * int(r['returned']) / int(r['removals']):.1f}\\%)" for r in (fu[g, "365"], by[g, "rule"], by[g, "other"])]
        out.append(" & ".join([lab] + c) + r" \\")
    return "\n".join(out)


def release_table():
    out = []
    for r in rows("data", "analysis", "T7-pbjs-release-removals.csv"):
        last = r["release"].startswith("12.0")
        out.append(" & ".join([("12.0 (branch)" if last else r["release"]), "n/a" if last else r["date"], r["live_day_before"], r["removed"],
                               f"{100 * int(r['removed']) / int(r['live_day_before']):.0f}", r["enforcement"], r["cleanup"], r["firm"], r["unstated"],
                               "n/a" if last else r["came_back"], "n/a" if last or not r["median_days_to_return"] else f"{float(r['median_days_to_return']):.0f}"]) + r" \\")
    return "\n".join(out)


def return_types():
    ev = [r for r in rows("data", "ecosystems", "pbjs-reentry-evidence.csv") if r["major_release"] in ("1.0", "3.0", "5.0") and r["exit_class"] in ("project", "enforcement", "cleanup")]
    assert len(ev) == sum(int(r["came_back"]) for r in rows("data", "analysis", "T7-pbjs-release-removals.csv") if r["release"] in ("1.0", "3.0", "5.0")), len(ev)
    lab = [("version_or_compliance", "Update to the release or its rules"), ("restore", "Restore of the deleted code"),
           ("new_submission", "Submitted as a new adapter"), ("other", "Other")]
    have = set(r["return_type"] for r in ev)
    assert have == {k for k, _ in lab}, have
    c = Counter((r["major_release"], r["return_type"]) for r in ev)
    out = [" & ".join([t] + [str(c[(m, k)]) for m in ("1.0", "3.0", "5.0")] + [str(sum(c[(m, k)] for m in ("1.0", "3.0", "5.0")))]) + r" \\" for k, t in lab]
    tot = [[r for r in ev if r["major_release"] == m] for m in ("1.0", "3.0", "5.0")] + [ev]
    out.append(r"\midrule")
    out.append("All returns & " + " & ".join(str(len(t)) for t in tot) + r" \\")
    out.append("By someone who had committed to the adapter & " + " & ".join(str(sum(int(r["returning_owner"]) for r in t)) for t in tot) + r" \\")
    out.append("By one of the 30 most active committers & " + " & ".join(str(sum(int(r["core_committer"]) for r in t)) for t in tot) + r" \\")
    out.append("Median days to return & " + " & ".join(f"{statistics.median(int(r['days']) for r in t):.0f}" for t in tot) + r" \\")
    return "\n".join(out)


def presence_table():
    """Prebid.js project removals with a year of follow-up, by presence in Prebid Server that day."""
    pre = [r for r in rows("data", "ecosystems", "pbjs-pbs-presence.csv") if r["followup"] == "1"]
    out = []
    for lab, rs in [(m, [r for r in pre if r["major_release"] == m]) for m in ("1.0", "3.0", "5.0")] + [("All project removals", pre)]:
        if lab.startswith("All"):
            out.append(r"\midrule")
        c = [[r for r in rs if r[k] == v] for k in ("pbs_live", "pbs_live_firm") for v in ("1", "0")]
        out.append(" & ".join([lab] + [f"{sum(r['reentered'] == '1' for r in x)} of {len(x)}" for x in c]) + r" \\")
    return "\n".join(out)


def utc(stamp):
    return dt.datetime.fromisoformat(stamp).astimezone(dt.timezone.utc).date().isoformat()


def heads_table():
    out = []
    order = list(NAME)  # same order as the other tables
    for r in sorted(rows("data", "ecosystems", "screen", "heads.csv"), key=lambda r: order.index(r["ecosystem"])):
        assert r["matches_screen"] == "1", r["ecosystem"]
        note = f" ({r['table']})" if r["table"] in ("raw", "curated") else ""
        repo = r["repository"].replace("_", r"\_")
        rest = ""
        if len(repo) > 36:  # break a long name after the owner so the column stays narrow
            repo, tail = repo.split("/")
            repo, rest = repo + "/", f"\n & \\texttt{{{tail}}} & & & \\\\"
        out.append(f"{NAME[r['ecosystem']]}{note} & \\texttt{{{repo}}} & {utc(r['committed'])} & \\texttt{{{r['commit'][:12]}}} & {int(r['modules']):,}" + r" \\" + rest)
    return "\n".join(out)


# rows of Figure 1: (kind of project, [ecosystems])
DOTS = [[("Ad auctions", ["prebid.js", "pbs-go"]), ("Home automation", ["home-assistant"]), ("Payments", ["activemerchant"])],
        [("Firmware", ["u-boot", "coreboot"])],
        [("Integration framework", ["camel"]), ("AI frameworks", ["llamaindex", "langchain"]), ("Observability", ["otel", "telegraf"])],
        [("Data and workflow connectors", ["airbyte", "segment", "rudderstack", "superset", "n8n"]), ("Sign-in", ["authjs"])]]


def fig_dots():
    """One dot per curated removal, filled if the module came back, open if it has not."""
    short = {"pbs-go": "Prebid Server"}
    pitch, gap, W = 0.058, 0.17, 6.5  # inches
    pers, y, H = (10, 10, 10, 5), 0.24, 0.24  # dots per column in each row
    H += sum(p * pitch + 0.5 for p in pers) - 0.08
    fig = plt.figure(figsize=(W, H))
    a = fig.add_axes([0, 0, 1, 1])
    a.set_xlim(0, W); a.set_ylim(H, 0); a.axis("off")
    n = {e: (int(EST[("curated", e)]["exits"]), int(EST[("curated", e)]["returned"])) for e in NAME}
    shown = [e for r in DOTS for _, es in r for e in es]
    assert sorted(shown) == sorted(e for e in NAME if e != "other 16")
    assert tuple(sum(n[e][i] for e in shown if e != "prebid.js") for i in (0, 1)) == n["other 16"]
    back, out = [], []
    for i, r in enumerate(DOTS):
        per = pers[i]
        wide = [max(-(-n[e][0] // per) * pitch, 0.92) for _, es in r for e in es]
        # the slack goes between the blocks, so every row spans the figure
        space = (W - 0.09 - sum(wide)) / (len(wide) - 1)
        assert space >= gap, (r, space)
        x = 0.03
        for kind, es in r:
            a.text(x, y + 0.08, kind.upper(), fontsize=6.3, color=INK2, va="center")
            for e in es:
                ex, rt = n[e]
                a.text(x, y + 0.21, short.get(e, NAME[e]), fontsize=8, color=INK, va="center", weight="bold")
                a.text(x, y + 0.34, f"{rt} of {ex} returned", fontsize=7, color=INK, va="center")
                for k in range(ex):
                    (back if k < rt else out).append((x + 0.03 + (k // per) * pitch, y + 0.45 + (k % per) * pitch))
                x += max(-(-ex // per) * pitch, 0.92) + space
        y += per * pitch + 0.5
    dot = dict(ls="", marker="o", clip_on=False)
    a.plot(*zip(*out), ms=2.7, mfc="white", mec="#9a9a9a", mew=0.45, **dot)
    a.plot(*zip(*back), ms=3.2, mfc="#0f4c97", mec="#0f4c97", mew=0.3, **dot)
    a.plot([0.09], [0.1], ms=3.2, mfc="#0f4c97", mec="#0f4c97", mew=0.3, **dot)
    a.text(0.17, 0.1, "removal followed by a return", fontsize=7.5, color=INK, va="center")
    a.plot([1.75], [0.1], ms=2.7, mfc="white", mec="#9a9a9a", mew=0.45, **dot)
    a.text(1.83, 0.1, "removal with no return yet", fontsize=7.5, color=INK, va="center")
    fig.savefig(os.path.join(OUT, "figures", "fig-dots.pdf"))


def fig_curves():
    cv = rows("data", "ecosystems", "comparison", "curves.csv")
    lab = {"first": ("First-exit survival", BLUE), "occ": ("In-tree probability", ORANGE), "head": ("Survival to a final exit", AQUA)}
    fig, ax = plt.subplots(1, 2, figsize=(6.5, 2.9), sharey=True)
    for a, eco, title in ((ax[0], "prebid.js", "Prebid.js"), (ax[1], "other 16", "Other 16 ecosystems, pooled")):
        for k, (l, c) in lab.items():
            r = [x for x in cv if x["population"] == "curated" and x["ecosystem"] == eco and x["curve"] == k]
            t = [int(x["months"]) / 12 for x in r]
            if k != "head":
                a.fill_between(t, [float(x["lo"]) for x in r], [float(x["hi"]) for x in r], color=c, alpha=0.10, lw=0)
            a.plot(t, [float(x["value"]) for x in r], color=c, label=l)
        a.set_title(title, fontsize=9.5, color=INK, loc="left")
        a.set_xlim(0, 8); a.set_ylim(0, 1); a.grid(axis="y"); a.set_axisbelow(True)
        a.set_xlabel("Years since the module entered the tree")
    ax[0].set_ylabel("Share of modules")
    h, l = ax[0].get_legend_handles_labels()
    fig.legend(h, l, loc="upper center", ncol=3, bbox_to_anchor=(0.5, 1.04), fontsize=8.5)
    fig.tight_layout(rect=(0, 0, 1, 0.95))
    fig.savefig(os.path.join(OUT, "figures", "fig-curves.pdf"), bbox_inches="tight")


def fig_gaps():
    es = [e for e in NAME if EST[("curated", e)]["gap_occ"]]
    es.sort(key=lambda e: (e == "other 16", -float(EST[("curated", e)]["gap_occ"])))
    fig, a = plt.subplots(figsize=(6.5, 3.5))
    for i, e in enumerate(es):
        r = EST[("curated", e)]
        c = BLUE if e == "prebid.js" else INK2
        a.plot([float(r["gap_occ_lo"]), float(r["gap_occ_hi"])], [i, i], color=c, lw=1.6, solid_capstyle="round")
        a.plot(float(r["gap_occ"]), i, "o", ms=5, color=c)
    a.annotate(f"{float(EST[('curated', 'prebid.js')]['gap_occ']):.2f}", (float(EST[("curated", "prebid.js")]["gap_occ"]), 0), xytext=(0, 6),
               textcoords="offset points", ha="center", color=INK, fontsize=9)
    a.set_yticks(range(len(es)), [NAME[e] for e in es], color=INK)
    a.set_ylim(len(es) - 0.4, -0.9); a.axvline(0, color=INK2, lw=0.8); a.grid(axis="x"); a.set_axisbelow(True)
    a.spines["left"].set_visible(False); a.tick_params(axis="y", length=0)
    a.set_xlabel("Return gap at five years, with 95% cluster-bootstrap interval")
    fig.tight_layout()
    fig.savefig(os.path.join(OUT, "figures", "fig-gaps.pdf"), bbox_inches="tight")


MODEL = {"targeted_commit_prior_year": "Active: a small commit in the year before", "pbs_live": "Live \\pbs{} adapter, same bidder code",
         "adstxt_listed": "Named in an archived ads.txt file", "age_days": "Age at removal, per doubling of days + 1", "removed_lines": "Lines at removal, per doubling of lines + 1"}


def model_table():
    with open(os.path.join(ROOT, "data", "ecosystems", "restore-cost", "return-model.csv"), newline="") as f:
        m = {r["factor"]: r for r in csv.DictReader(f) if r["model"] == "targeted activity"}
    return "\n".join(f"{lab} & {float(m[k]['odds_ratio']):.1f} & {float(m[k]['lo']):.1f} to {float(m[k]['hi']):.1f} \\\\" for k, lab in MODEL.items())


def rule_table():
    """When adapters met an announced rule: before the merge, or after being deleted."""
    lab = ["3.0 old functions, 26 Aug 2019", "5.0 advertiser domains, 12 Nov 2020", "5.0 listed by name, 23 Apr 2021"]
    keys = ("adapters", "met by the merge", "deleted in the merge", "meets a year later", "deleted, back and meets", "in the tree a year later, misses", "absent a year later")
    return "\n".join(" & ".join([l, *(r[k] for k in keys)]) + r" \\" for l, r in zip(lab, rows("data", "ecosystems", "rule-compliance", "summary.csv")))


def main():
    with open(os.path.join(OUT, "tables.tex"), "w") as f:
        f.write("% Generated by code/manuscript/comparison_exhibits.py; do not edit\n")
        for n, b in (("tablecurated", eco_table("curated")), ("tableraw", eco_table("raw")), ("tablescript", script_table()), ("tablecohorts", cohort_table()), ("tablechecks", check_table()), ("tablereleases", release_table()), ("tablereturns", return_types()), ("tablerule", rule_table()), ("tablepresence", presence_table()), ("tablemodel", model_table()), ("tableheads", heads_table())):
            f.write(f"\\newcommand{{\\{n}}}{{%\n{b}\n}}\n")
    fig_dots()
    fig_curves()
    fig_gaps()


if __name__ == "__main__":
    main()
