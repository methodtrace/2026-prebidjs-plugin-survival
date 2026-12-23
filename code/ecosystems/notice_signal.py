"""Was a module marked for removal before it was removed? Script-only signal, 17 ecosystems.

Read only in the tree of the removing commit's parent, so the outcome cannot leak in.
Two fields, each by a stated rule:
- module_notice: the first 40 lines of a non-code file of the module itself (docs, README, metadata,
  Kconfig, plus per-ecosystem doc pages named after it) contain "deprecat" or "obsolete" (ignoring
  "deprecated: false" style fields), or its MAINTAINERS file has status Obsolete. Only the head of
  each file is read, so a deprecated option further down does not count.
- project_notice: a project-wide notice file (changelog, upgrade or breaking-changes guide,
  release notes) has a line naming the module on the same or an adjacent line as "deprecat", "will be removed",
  "to be removed", "scheduled for removal" or "be dropped".
For each hit, the first commit carrying it (bisection over the history of the file that holds it)
gives notice_since and notice_days (to the removal).
Population: screen exits (data/ecosystems/screen/screen-exits.csv) and Camel raw exits, minus
non-module keys and minus exits whose key returns within one day (moves). No hand labels.
Usage: notice_signal.py <out.csv> <name=repo|ref|regex>...   (run from the repo root)
"""
import csv, collections, datetime as dt, fnmatch, os, re, subprocess, sys
from multiprocessing import Pool
OUT = sys.argv[1]
SPECS = {a.split("=", 1)[0]: a.split("=", 1)[1].split("|", 2) for a in sys.argv[2:]}
SPECS["camel"] = ["./clones/apache_camel.git", "main", r"^components/(?:[^/]+/)*?(camel-[^/]+)/src/main/"]
NOTICE = {  # project-wide notice files, fnmatch patterns
    "telegraf": ["CHANGELOG*.md", "docs/*.md"], "otel": ["CHANGELOG*.md", ".chloggen/*.yaml"],
    "activemerchant": ["CHANGELOG*"], "superset": ["UPDATING.md", "CHANGELOG*.md"], "rudderstack": ["CHANGELOG.md"],
    "n8n": ["packages/cli/BREAKING-CHANGES.md", "CHANGELOG.md"], "coreboot": ["Documentation/releases/*.md"],
    "u-boot": ["doc/develop/*.rst", "doc/develop/driver-model/*.rst", "README"], "authjs": ["packages/*/CHANGELOG.md", "CHANGELOG.md"],
    "camel": ["docs/user-manual/modules/ROOT/pages/camel-*-migration-guide*.adoc", "docs/user-manual/modules/ROOT/pages/camel-*-upgrade-guide*.adoc"],
    "home-assistant": [], "prebid.js": ["CHANGELOG*"], "pbs-go": ["CHANGELOG*"], "segment": [], "airbyte": [], "llamaindex": ["CHANGELOG.md"], "langchain": [],
}
DOCEXT = re.compile(r"(\.(md|markdown|adoc|rst|txt|ya?ml|json|toml)$|(^|/)(Kconfig[^/]*|MAINTAINERS|README[^/]*|HISTORY[^/]*|CHANGELOG[^/]*|board_info\.txt)$)", re.I)
SKIPJSON = re.compile(r"(package-lock|yarn\.lock|/test|/fixtures?/|__snapshots__)", re.I)
MARK = re.compile(r"deprecat|\bobsolete\b", re.I)
FALSEFIELD = re.compile(r"deprecat\w*\"?\s*[:=]\s*\"?(false|no|null|\"\")", re.I)
NOTE = re.compile(r"deprecat|will be removed|to be removed|scheduled for removal|be dropped|marked for removal", re.I)
norm = lambda k: k.lower().replace("-", "_")
def git(repo, *a): return subprocess.run(["git", "-C", repo] + list(a), capture_output=True, text=True, errors="replace").stdout
HEADLINES = 40  # only the head of a doc or metadata file: titles, status tables, descriptor blocks
def marked(text, path):
    if path.endswith("MAINTAINERS"): return bool(re.search(r"^S:\s*Obsolete", text, re.M))
    text = "\n".join(text.splitlines()[:HEADLINES])
    for m in MARK.finditer(text):
        if not FALSEFIELD.match(text, m.start()): return True
    return False
def variants(eco, key):
    last = key.split("/")[-1]; v = {key, key.replace("_", "-"), key.replace("_", " "), last, last.replace("_", "-")}
    if eco == "camel": v |= {key.replace("camel_", "").replace("_", "-"), key.replace("_", "-")}
    if eco == "airbyte": v |= {re.sub(r"^(source|destination)_", "", key).replace("_", "-")}
    return {x for x in v if len(x) >= 4}
def module_files(eco, repo, pat, tree, key):
    files = []
    for f in tree:
        m = pat.match(f)
        if not m: continue
        g = next(i for i in range(1, (m.lastindex or 0) + 1) if m.group(i))
        if norm(m.group(g)) != key: continue
        if m.end(g) < len(f) and f[m.end(g)] == "/":
            root = f[:m.end(g)] + "/"; files += [x for x in tree if x.startswith(root)]
        else:
            d = os.path.dirname(f); stem = os.path.basename(f).split(".")[0]
            files += [x for x in tree if os.path.dirname(x) == d and os.path.basename(x).startswith(stem)]
        break
    last = key.split("/")[-1].replace("_", "-")
    extra = {"airbyte": [rf"^docs/integrations/(sources|destinations)/{re.escape(re.sub(r'^(source|destination)-', '', last))}\.md$"],
             "coreboot": [rf"^Documentation/mainboard/.*{re.escape(last)}[^/]*\.md$"],
             "u-boot": [rf"^doc/board/.*{re.escape(last)}[^/]*\.rst$"],
             "prebid.js": [], "home-assistant": []}.get(eco, [])
    for rx in extra: files += [x for x in tree if re.search(rx, x)]
    return sorted(set(f for f in files if DOCEXT.search(f) and not SKIPJSON.search(f)))
def first_marked(repo, parent, path, test):
    hist = git(repo, "log", "--format=%H %ct", parent, "--", path).split("\n")
    hist = [h.split() for h in hist if h.strip()][::-1]  # oldest first
    lo, hi = 0, len(hist) - 1  # assume once marked, stays marked; find the earliest marked version
    if hi < 0: return None
    while lo < hi:
        mid = (lo + hi) // 2
        if test(git(repo, "show", f"{hist[mid][0]}:{path}")): hi = mid
        else: lo = mid + 1
    return dt.datetime.fromtimestamp(int(hist[lo][1]), dt.timezone.utc).date().isoformat()
def work(e):
    eco = e["ecosystem"]; repo, ref, rx = SPECS[eco]; pat = re.compile(rx)
    parent = e["source_commit"] + "^"
    tree = git(repo, "ls-tree", "-r", "--name-only", parent).splitlines()
    r = dict(e); r.update(module_notice=0, module_notice_file="", module_since="", project_notice=0, project_notice_file="", project_since="", n_module_doc_files=0)
    mf = module_files(eco, repo, pat, tree, e["module"]); r["n_module_doc_files"] = len(mf)
    for f in mf:
        t = git(repo, "show", f"{parent}:{f}")
        if marked(t, f):
            r.update(module_notice=1, module_notice_file=f, module_since=first_marked(repo, parent, f, lambda s, f=f: marked(s, f)) or ""); break
    V = variants(eco, e["module"])
    vre = re.compile(r"(?<![\w-])(" + "|".join(re.escape(v) for v in sorted(V, key=len, reverse=True)) + r")(?![\w-])", re.I) if V else None
    def pnote(text):
        L = text.splitlines()
        for i, l in enumerate(L):
            if vre and vre.search(l) and any(NOTE.search(x) for x in L[max(0, i - 1): i + 2]): return True
        return False
    for f in [x for x in tree if any(fnmatch.fnmatch(x, p) for p in NOTICE.get(eco, []))]:
        t = git(repo, "show", f"{parent}:{f}")
        if pnote(t):
            r.update(project_notice=1, project_notice_file=f, project_since=first_marked(repo, parent, f, pnote) or ""); break
    D = dt.date.fromisoformat
    r["module_days"] = (D(e["exit_date"]) - D(r["module_since"])).days if r["module_since"] else ""
    r["project_days"] = (D(e["exit_date"]) - D(r["project_since"])).days if r["project_since"] else ""
    return r
if __name__ == "__main__":
    nm = {(x["ecosystem"], x["module"]) for x in csv.DictReader(open("data/ecosystems/curated/screen-nonmodules.csv"))}
    rows = []
    for e in csv.DictReader(open("data/ecosystems/screen/screen-exits.csv")):
        if (e["ecosystem"], e["module"]) in nm: continue
        rows.append({k: e[k] for k in ("ecosystem", "module", "exit_date", "source_commit", "same_commit_exits", "return_date", "gap_days")})
    for e in csv.DictReader(open("data/ecosystems/camel/camel-exits-raw.csv")):
        g = (dt.date.fromisoformat(e["return_date"]) - dt.date.fromisoformat(e["exit_date"])).days if e["return_date"] else ""
        rows.append({"ecosystem": "camel", "module": norm(e["module"]), "exit_date": e["exit_date"], "source_commit": e["exit_commit"],
                     "same_commit_exits": e["n_removed_in_commit"], "return_date": e["return_date"], "gap_days": g})
    rows = [r for r in rows if not (r["gap_days"] != "" and int(r["gap_days"]) <= 1)]
    only = os.environ.get("ONLY")
    if only: rows = [r for r in rows if r["ecosystem"] in only.split(",")]
    with Pool(os.cpu_count() or 1) as p: res = p.map(work, rows, chunksize=4)
    with open(OUT, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(res[0])); w.writeheader(); w.writerows(res)
    c = collections.Counter((r["ecosystem"], r["module_notice"], r["project_notice"]) for r in res)
    for k in sorted(c): print(k, c[k])
