"""Exit reasons for the screened ecosystems from commit messages and PR text.

Ordered rules over the deleting commit's message (and PR description when the
commit body is thin), then hand readings in data/ecosystems/curated/screen-hand.csv
(ecosystem,module,exit_date,reason,note), which override the rules.
Usage: screen_classify.py <screen-exits-src.csv> <exit-messages.csv> <pr-text.csv> <hand.csv> <out.csv>
"""
import csv, re, sys
RULES = [
    ("reverted", r"^revert\b(?!\s*\"?\s*revert)"),
    ("restructure", r"\bmov(e|ed|es|ing)\b .{0,60}\b(in)?to\b|\bvendor (sub)?dir|common .{0,30}(board )?director|\bfactori[sz]|derivatives?\b.{0,80}\buse\b|same (u-boot )?board|\bstandardi[sz]e names|renames? (target|folder)|\bconvert\S* .{0,40}\bto\b .{0,40}(board|variant)|\bunder board/|into vendor dir|transform(ed)? into (a )?variant|convert\S* .{0,40}\bvariants?\b|\bas (a )?variants?\b|\brenam(e|ed|ing)\b|\bmerge\S* .{0,60}\binto\b|\bsplit\b|\bconsolidat|\bunif(y|ied)\b|\bintegrate\b.{0,40}\binto\b|\bvariants?\b|\bdeduplicat|\bsub-board|\b-> \brestructur|\breorgani[sz]"),
    ("relocated", r"out[- ]of[- ]tree|separate (repo|repository|package)|own (repo|repository|package)|moved? to (a |its |the )?(own |separate |new |dedicated )?(repo|repository|package)|standalone package|partner package|install(ed)? .{0,40}directly|maintained (by .{0,40})?(outside|elsewhere|externally)|langchain-[a-z]+ package|sep(arate)? repo"),
    ("firm_request", r"request(ed)? by (the )?(vendor|company|team|maintainers? of)|at (the|their) request|on behalf of|asked us to remove|we are (removing|deprecating) our|per (vendor|partner) request"),
    ("rule_noncompliant", r"not (been |yet )?(converted|migrated|updated)|by the deadline|missed .{0,20}deadline|conversion deadline|\bdeadlines?\b|doesn.?t select config_dm|not select config_dm|without (of|dm) support|has not compiled|not compiled|cannot be built|can not pass compile|compile problems|incorrect way|\bis wrong\b|non-standard|only (one )?(last )?user of|only board that still|to (driver model|dm|generic board|kconfig|board_init_f|of_control)|generic[_ ]board|\bbroken\b|does ?n.?t (build|compile)|fails? to (build|compile)|build (failure|errors?|broken)|no longer (builds|compiles)|late_cbmem_init|early_cbmem_init|legacy_smp_init|mandatory features|which this platform lacks|moved to the .{0,20}branch|not building|doesn.?t even compile|causes builds to fail|romcc|cache[- ]as[- ]ram|\bcar\b|non-car|depends on removed|still (uses|using|requires)|not compliant|non[- ]?compliant|failing (tests|ci)|tests? fail"),
    ("superseded", r"supersed|replaced (by|with)|in fav(ou)?r of|\bduplicat|no need .{0,40}(separate|exist)|covered by|(just )?a specialized version|users should use|is sufficient for|now supported via|now (handled|supported|provided) by|use .{0,30} instead|deprecated in favor|newer version|\bv2\b.{0,40}(replac|instead)"),
    ("unmaintained", r"orphan|unmaintained|no (active )?maintainer|maintainer (has been )?unresponsive|emails? .{0,60}bouncing|without active maintenance|no one using|older than \d+ years|almost \d+ years old|no known users|doubt anyone uses|not (being )?worked on|no plan to continue|not used anymore|no longer (required|used|needed)|not longer used|\bold and unsupported|\bnot actively maintained|not maintained|no longer maintained|nobody (uses|maintains|cares)|no users?\b|unused|inactive|stale|outdated|out of date|fallen behind|bit[- ]?rot|abandon|no response|low (quality|usage)|rarely used|dead code|lack of (usage|use|interest)"),
    ("defunct", r"end[- ]of[- ]life|\beol\b|discontinu|no longer (available|sold|exists|offered|operat)|shut ?(down|ting)|sunset|obsolete|never (shipped|released|made it|went into production|left prototyping)|cancel+ed|prototype\b|is gone\b|\bis dead\b|\bdead\b|never (worked|completed|existed|really existed)|was never completed|unobtainable|terminated|not (publicly )?available|unfinished|non-working|no longer supported/manufactured|does not even exist|not ready (to|for) release|unreleased|ancient|legacy hardware|api (was |is )?(retired|deprecated|removed)|service (closed|ended)|company .{0,20}(closed|acquired)"),
]
RULES = [(n, re.compile(p, re.I | re.M)) for n, p in RULES]
NOISE = re.compile(r"^(signed-off-by|co-authored-by|change-id|reviewed-(on|by)|tested-by|acked-by|git-svn-id|cc:|reported-by|suggested-by).*$", re.I | re.M)
SUBJECT_ONLY = {"reverted", "restructure"}
def classify(text):
    t = NOISE.sub("", text); subj = t.splitlines()[0] if t else ""
    for n, p in RULES:
        hay = subj if n in SUBJECT_ONLY else t
        if p.search(hay): return n, p.search(hay).group(0)
    return "unstated", ""
# Ecosystems with their own curated exit tables (data/events, data/ecosystems/curated).
# Their screen rows carry no rule label, so no unreviewed reason gets published.
DEEP = {"prebid.js", "pbs-go", "otel", "telegraf", "home-assistant"}
if __name__ == "__main__":
    ex, msg, prt, hand, out = sys.argv[1:6]
    M = {(r["ecosystem"], r["commit"]): r["message"] for r in csv.DictReader(open(msg))}
    P = {}
    try:
        for r in csv.DictReader(open(prt)): P[(r["ecosystem"], r["pr"])] = r["title"] + "\n" + r["description"]
    except FileNotFoundError: pass
    H = {}; HC = {}
    try:
        for r in csv.DictReader(open(hand)):
            if r.get("module"): H[(r["ecosystem"], r["module"], r["exit_date"])] = (r["reason"], r["note"])
            else: HC[(r["ecosystem"], r["commit"])] = (r["reason"], r["note"])
    except FileNotFoundError: pass
    rows = []
    for r in csv.DictReader(open(ex)):
        m = M.get((r["ecosystem"], r["source_commit"]), "")
        pr = re.search(r"\(#(\d+)\)", m.splitlines()[0] if m else "") or re.search(r"Merge pull request #(\d+)", m)
        prtext = P.get((r["ecosystem"], pr.group(1)), "") if pr else ""
        reason, ev = classify(m.splitlines()[0] + "\n" + "\n".join(m.splitlines()[1:]) + "\n" + prtext) if m else ("unstated", "")
        src = "rule"
        if r["ecosystem"] in DEEP:
            reason, ev, src = "uncurated", "", "see the ecosystem's curated table"
        k = (r["ecosystem"], r["module"], r["exit_date"])
        if k in H: reason, ev = H[k]; src = "hand"
        elif (r["ecosystem"], r["source_commit"]) in HC: reason, ev = HC[(r["ecosystem"], r["source_commit"])]; src = "hand"
        rows.append({"ecosystem": r["ecosystem"], "module": r["module"], "exit_date": r["exit_date"],
                     "source_commit": r["source_commit"], "pr": pr.group(1) if pr else "", "return_date": r["return_date"],
                     "gap_days": r["gap_days"], "reason": reason, "evidence": ev[:120], "source": src,
                     "subject": (m.splitlines()[0] if m else r["subject"])[:160]})
    with open(out, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0])); w.writeheader(); w.writerows(rows)
    import collections
    c = collections.defaultdict(collections.Counter)
    for r in rows: c[r["ecosystem"]][r["reason"]] += 1
    for e, v in c.items(): print(e, dict(v.most_common()))
