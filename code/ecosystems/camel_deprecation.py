"""Was a Camel component deprecated when it was removed, and since which release.

Reads the component's generated metadata JSON (component, dataformat or language descriptor)
in the tree of the removal commit's parent: "deprecated" and "deprecatedSince". Lead time is
the removal release date minus the date of the camel-<deprecatedSince>.0 release.
Components with no descriptor (mostly before 2.17) are marked unknown.
Usage: camel_deprecation.py <clone> <camel-exits.csv>   (adds columns in place)
"""
import csv, json, os, re, subprocess, sys
from multiprocessing import Pool
repo, path = sys.argv[1:3]
def git(*a): return subprocess.run(["git", "-C", repo] + list(a), capture_output=True, text=True, errors="replace").stdout
TAGS = {l.split()[0]: l.split()[1] for l in git("for-each-ref", "--format=%(refname:short) %(creatordate:short)", "refs/tags/camel-*").splitlines()}
def look(arg):
    key, h = arg
    files = [f for f in git("ls-tree", "-r", "--name-only", h + "^", "components").splitlines()
             if re.search(r"/%s/src/(generated|main)/resources/.*\.json$" % re.escape(key), f)]
    dep, since = "unknown", ""
    for f in files:
        try: d = json.loads(git("show", f"{h}^:{f}"))
        except Exception: continue
        for kind in ("component", "dataformat", "language", "other"):
            if isinstance(d, dict) and kind in d and isinstance(d[kind], dict) and "deprecated" in d[kind]:
                c = d[kind]; v = bool(c.get("deprecated")) if not isinstance(c.get("deprecated"), str) else c["deprecated"] == "true"
                if dep != "yes": dep = "yes" if v else "no"
                since = since or c.get("deprecatedSince", "")
    return arg, dep, since
rows = list(csv.DictReader(open(path)))
todo = sorted({(r["module"], r["exit_commit"]) for r in rows if r["exit_type"] == "real"})
with Pool(os.cpu_count() or 1) as p: res = {a: (d, s) for a, d, s in p.map(look, todo)}
def tagdate(v):
    m = re.match(r"(\d+)\.(\d+)", v or ""); return TAGS.get(f"camel-{m.group(1)}.{m.group(2)}.0", "") if m else ""
import datetime as dt
for r in rows:
    d, s = res.get((r["module"], r["exit_commit"]), ("", ""))
    r["deprecated_at_removal"] = d; r["deprecated_since"] = s; td = tagdate(s); r["deprecated_since_date"] = td
    r["lead_days"] = (dt.date.fromisoformat(r["release_date"]) - dt.date.fromisoformat(td)).days if td and r["release_date"] else ""
with open(path, "w", newline="") as f:
    w = csv.DictWriter(f, fieldnames=list(rows[0])); w.writeheader(); w.writerows(rows)
import collections
print(collections.Counter((r["release"] if r["major_release"] == "1" else "other", r["deprecated_at_removal"]) for r in rows if r["exit_type"] == "real"))

# Fallback for components without a JSON descriptor (before about 2.20): the doc title carries
# "(deprecated)". deprecated_since = first camel-2.Y.0 release whose doc title says so.
def adoc(arg):
    key, h = arg
    files = [f for f in git("ls-tree", "-r", "--name-only", h + "^", "components/" + key).splitlines() if f.endswith(".adoc") and "/src/main/docs/" in f]
    if not files: return arg, "unknown", ""
    title = "\n".join(git("show", f"{h}^:{f}").splitlines()[:3] for f in files[:1]) if False else "\n".join(git("show", f"{h}^:{files[0]}").splitlines()[:3])
    if "deprecated" not in title.lower(): return arg, "no", ""
    rel = sorted((tuple(map(int, m.groups())), t) for t in TAGS if (m := re.fullmatch(r"camel-(\d+)\.(\d+)\.0", t)))
    for _, t in rel:
        if TAGS[t] > (TAGS.get("camel-3.0.0") or "9999"): break
        fs = [f for f in git("ls-tree", "-r", "--name-only", t, "components/" + key).splitlines() if f.endswith(".adoc") and "/src/main/docs/" in f]
        if fs and "deprecated" in "\n".join(git("show", f"{t}:{fs[0]}").splitlines()[:3]).lower():
            return arg, "yes", t[len("camel-"):-2]
    return arg, "yes", ""
todo2 = sorted({(r["module"], r["exit_commit"]) for r in rows if r["exit_type"] == "real" and r["deprecated_at_removal"] == "unknown"})
with Pool(os.cpu_count() or 1) as p: res2 = {a: (d, s) for a, d, s in p.map(adoc, todo2)}
for r in rows:
    k = (r["module"], r["exit_commit"])
    if k in res2:
        d, s = res2[k]; r["deprecated_at_removal"] = d; r["deprecated_since"] = s; td = tagdate(s); r["deprecated_since_date"] = td
        r["lead_days"] = (dt.date.fromisoformat(r["release_date"]) - dt.date.fromisoformat(td)).days if td and r["release_date"] else ""
with open(path, "w", newline="") as f:
    w = csv.DictWriter(f, fieldnames=list(rows[0])); w.writeheader(); w.writerows(rows)
print("after doc fallback", collections.Counter((r["release"] if r["major_release"] == "1" else "other", r["deprecated_at_removal"]) for r in rows if r["exit_type"] == "real"))

# Reconcile with the removal commit message: a message that calls the component deprecated
# counts as a deprecation notice even where the metadata or doc title does not carry it.
for r in rows:
    if r["exit_type"] == "real" and r["deprecated_at_removal"] != "yes" and re.search(r"deprecat", r["exit_subject"], re.I):
        r["deprecated_at_removal"] = "yes"; r["note"] = (r["note"] + "; " if r["note"] else "") + "deprecation from the commit message"
with open(path, "w", newline="") as f:
    w = csv.DictWriter(f, fieldnames=list(rows[0])); w.writeheader(); w.writerows(rows)
print("after message reconcile", collections.Counter((r["release"] if r["major_release"] == "1" else "other", r["deprecated_at_removal"]) for r in rows if r["exit_type"] == "real"))
