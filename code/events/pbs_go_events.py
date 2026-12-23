#!/usr/bin/env python3
"""Per-adapter event table for Prebid Server (Go) from its git history.

Usage: pbs_go_events.py <bare-or-normal clone of prebid/prebid-server> <out dir>

Identity model:
- module: a directory adapters/<dir>/ holding at least one non-test .go file and
  registered to at least one bidder name somewhere in its life.
- bidder name: a key in a registration map (pbs_light.go, router/router.go,
  exchange/adapter_map.go, exchange/adapter_builders.go) or a static/bidder-info
  yaml with aliasOf. Each name maps to one module.
- adapter_id: lowercase of the first bidder name ever mapped to the module lineage
  (directory name if never registered). Stable across directory and name renames.
Only first-parent commits of the default branch are walked.
"""
import os, re, subprocess, sys
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from events_core import build

REPO = None
REG_FILES = ["pbs_light.go", "router/router.go", "exchange/adapter_map.go",
             "exchange/adapter_builders.go"]
WATCH = ["adapters", "openrtb_ext/bidders.go", "static/bidder-info"] + REG_FILES

# Documented one-off commits whose events need a reading note (checked by hand).
KNOWN = {
    # #2353 moved default-disabled flags from config/config.go into bidder-info yaml;
    # these adapters were already off by default (host must configure them), so the
    # date is a config migration, not a decision to disable.
    "fb564dd4c": "config migration (#2353): default-disabled flag moved from config.go; not a dated disable",
}

# Curated successions (predecessor adapter_id, successor adapter_id): reason.
SUCCESSIONS = {
    ("adform", "adf"): "Adform adds an OpenRTB adapter (adf, 'adformOpenRTB', PR #1815), then removes "
                       "its original adapter and keeps adform as an alias of adf (PR #2055)",
    ("appnexus", "msft"): "Microsoft adds an OpenRTB adapter (msft, PR #4592) alongside its AppNexus "
                          "adapter; Microsoft announced AppNexus adapter retirement for March 2027 "
                          "(PPC Land 2026-12-16, citing a Microsoft post of 2026-12-10)",
}

def git(*args):
    return subprocess.run(["git", "-C", REPO, *args], check=True,
                          capture_output=True, text=True).stdout

def show(c, path):
    r = subprocess.run(["git", "-C", REPO, "show", f"{c}:{path}"],
                       capture_output=True, text=True)
    return r.stdout if r.returncode == 0 else ""

IMPORT_RE = re.compile(r'^\s*(?:(\w+)\s+)?"[^"]*/adapters/([^"/]+)(?:/[^"]*)?"', re.M)
CONST_RE = re.compile(r'\b(Bidder\w+)\s+BidderName\s*=\s*"([^"]+)"')
KEY_RE = re.compile(r'^\s*(openrtb_ext\.Bidder\w+|"[\w.-]+")\s*:\s*(.+)$', re.M)
IDENT_RE = re.compile(r'\b(\w+)\.')
FLAT_RE = re.compile(r'\badapters\.New(\w+?)Adapter\(')

def state_at(c):
    """Return (dirs, names{name: dir}, aliases_cfg{name: parentname}, disabled set)."""
    files = git("ls-tree", "-r", "--name-only", c, "--", "adapters").split("\n")
    dirs, flat = set(), set()
    for f in files:
        p = f.split("/")
        if len(p) >= 3 and f.endswith(".go") and not f.endswith("_test.go"):
            dirs.add(p[1])
        elif len(p) == 2 and f.endswith(".go") and not f.endswith("_test.go"):
            flat.add(p[1][:-3])   # 2017 layout: one file per adapter in package adapters
    consts = dict(CONST_RE.findall(show(c, "openrtb_ext/bidders.go")))
    names = {}
    for rf in REG_FILES:
        src = show(c, rf)
        if not src:
            continue
        pkg = {}
        for alias, d in IMPORT_RE.findall(src):
            pkg[alias or d] = d
            # an unaliased import is named by the package clause, which may differ from the
            # directory (sa_lunamedia declares package salunamedia)
            pkg.setdefault(d.replace("_", "").replace("-", "").lower(), d)
        for key, rhs in KEY_RE.findall(src):
            if key.startswith('"'):
                name = key.strip('"')
            else:
                name = consts.get(key.split(".", 1)[1])
                if name is None:
                    continue
            for ident in IDENT_RE.findall(rhs):
                if ident in pkg or ident.lower() in pkg:
                    names.setdefault(name.lower(), pkg.get(ident, pkg.get(ident.lower())))
                    break
            else:
                m = FLAT_RE.search(rhs)
                if m and m.group(1).lower() in flat:
                    names.setdefault(name.lower(), m.group(1).lower())
    alias_cfg, disabled, domain = {}, set(), {}
    out = subprocess.run(["git", "-C", REPO, "grep", "-E", r"^(aliasOf|disabled):|^\s+email:",
                          c, "--", "static/bidder-info"], capture_output=True, text=True).stdout
    for line in out.splitlines():
        m = re.match(r'[^:]+:static/bidder-info/([^/]+)\.ya?ml:\s*(aliasOf|disabled|email):\s*["\']?([^"\'#\s]*)', line)
        if not m:
            continue
        n, k, v = m.group(1).lower(), m.group(2), m.group(3)
        if k == "aliasOf" and v:
            alias_cfg[n] = v.lower()
        elif k == "disabled" and v.lower() == "true":
            disabled.add(n)
        elif k == "email" and "@" in v:
            domain[n] = v.rsplit("@", 1)[1].lower()
    dirs |= {f for f in flat if f in set(names.values())}
    return sorted(dirs), names, alias_cfg, sorted(disabled), domain

def renames(c):
    """Directory renames in commit c: {old_dir: new_dir} by git -M50% on non-test .go."""
    out = git("diff", "-M50%", "--name-status", "--diff-filter=R", f"{c}^", c, "--", "adapters")
    votes = defaultdict(lambda: defaultdict(int))
    for line in out.splitlines():
        parts = line.split("\t")
        if len(parts) != 3:
            continue
        a, b = parts[1].split("/"), parts[2].split("/")
        if len(a) >= 3 and len(b) >= 3 and a[1] != b[1] and not parts[1].endswith("_test.go"):
            votes[a[1]][b[1]] += 1
    return {a: max(v, key=v.get) for a, v in votes.items()}

def work(c):
    return c, state_at(c)

def main():
    global REPO
    REPO, outdir = sys.argv[1], sys.argv[2]
    os.environ["TZ"] = "UTC"
    head = git("symbolic-ref", "--short", "HEAD").strip()
    log = git("log", "--first-parent", "--reverse", "--format=%H\t%cd\t%s",
              "--date=format-local:%Y-%m-%d", head, "--", *WATCH)
    commits = [l.split("\t", 2) for l in log.splitlines()]
    with ProcessPoolExecutor(max_workers=os.cpu_count()) as ex:
        states = dict(ex.map(work, [c for c, _, _ in commits], chunksize=16))

    build(commits, states, renames, outdir, "pbs-go", "pbs-go",
          lambda d: f"adapters/{d}", lambda n: f"static/bidder-info/{n}.yaml", KNOWN, SUCCESSIONS)


if __name__ == "__main__":
    main()
