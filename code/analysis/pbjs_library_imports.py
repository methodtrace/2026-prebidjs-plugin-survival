#!/usr/bin/env python3
"""Which Prebid.js bid adapters import a shared libraries/<name>Utils module, at each year-end.

White-label hosting in Prebid.js takes two forms: a module with a long alias list (seen by the
event table as alias rows) and a shared library imported by many thin modules that keep their own
bidder codes (teqblazeUtils). The second form leaves no alias row, so the code-host lens needs the
imports. Prebid Server has no such pattern: at the heads used, no Go adapter imports another adapter's
package and only one Java bidder imports another bidder's class (checked with git grep).

Usage (from the repo root, needs a full bare clone; about 10 s):
  git clone -q --bare https://github.com/prebid/Prebid.js.git .local-data/pbjs-full.git
  python3 code/analysis/pbjs_library_imports.py .local-data/pbjs-full.git
Writes data/analysis/pbjs-library-imports.csv: one row per (year_end, adapter_id, library), with the
imported names and core = 1 when one of them builds the request, parses the response or builds the spec.
"""
import os
import re
import subprocess
import sys

sys.path.insert(0, os.path.dirname(__file__))
import common as C  # noqa: E402

repo = sys.argv[1]
git = lambda *a: subprocess.run(["git", "-C", repo, *a], capture_output=True, text=True).stdout  # noqa: E731
LIB = re.compile(r"""['"][./]*libraries/([A-Za-z0-9_]+Utils)(?:/[^'"]*)?['"]""")
IMP = re.compile(r"""import\s*(?:type\s*)?\{([^}]*)\}\s*from\s*['"][./]*libraries/([A-Za-z0-9_]+Utils)[^'"]*['"]""", re.S)
# Imported names that build the bid request or parse the response (or build the whole spec): when a
# module takes one of these from a vendor library, that library's code serves the module's bids.
CORE = re.compile(r"(build|interpret|get)\w*(request|response)|create\w*spec|makebasespec", re.I)


def is_core(name):
    """Native-asset and user-sync helpers (buildNativeRequest, getSyncResponse) do not build the bid; they do not count."""
    return bool(CORE.search(name)) and "native" not in name.lower() and "sync" not in name.lower()


FILE = re.compile(r"^modules/([A-Za-z0-9_-]+?)BidAdapter(?:\.(?:js|ts)|/[^/]+\.(?:js|ts))$")

# file stem -> identity, from the paths the event table recorded at each add (a later .js to .ts move
# keeps the stem); bidder codes are the fallback
STEM = {}
for e in C.events("pbjs"):
    m = FILE.match(e["path"] or "")
    if m and e["event"] == "add":
        STEM[m.group(1).lower()] = e["adapter_id"]

rows = []
for y in range(2015, 2027):
    day = min(f"{y}-12-31", C.END["pbjs"].isoformat())
    sha = git("rev-list", "-1", "--first-parent", f"--before={day}T23:59:59Z", "master").strip()
    mods, _ = C.live_units("pbjs", day)
    by_code = {}
    for a, code in mods.items():
        by_code.setdefault(code, a)
        by_code.setdefault(a, a)
    hits = git("grep", "-l", "-E", r"libraries/[A-Za-z0-9_]+Utils", sha, "--", "modules")
    for line in hits.split():
        path = line.split(":", 1)[1]
        m = FILE.match(path)
        if not m:
            continue
        stem = m.group(1).lower()
        a = STEM.get(stem) if STEM.get(stem) in mods else by_code.get(stem)
        if a is None:
            rows.append({"year": y, "year_end": day, "commit": sha[:10], "adapter_id": "", "module_file": path,
                         "library": "", "imported": "", "core": "",
                         "note": "file not matched to a live module"})
            continue
        src = git("show", f"{sha}:{path}")
        names = {}
        for body, lib in IMP.findall(src):
            for n in body.split(","):
                n = n.strip().split(" as ")[0].replace("type ", "").strip()
                if n:
                    names.setdefault(lib, set()).add(n)
        for lib in sorted(set(LIB.findall(src))):
            nm = sorted(names.get(lib, ()))
            rows.append({"year": y, "year_end": day, "commit": sha[:10], "adapter_id": a, "module_file": path,
                         "library": lib, "imported": " ".join(nm),
                         "core": int(any(is_core(n) for n in nm)), "note": ""})
C.write(rows, "data", "analysis", "pbjs-library-imports.csv",
        fields=["year", "year_end", "commit", "adapter_id", "module_file", "library", "imported", "core", "note"])
print(f"{len(rows)} rows; unmatched files: {sum(1 for r in rows if not r['adapter_id'])}")
