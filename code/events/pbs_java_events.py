#!/usr/bin/env python3
"""Per-adapter event table for Prebid Server Java from its git history.

Usage: pbs_java_events.py <clone of prebid/prebid-server-java> <out dir>

Identity model, matching the Go table (data/events/README.md):
- module: a directory <root>/(adapter|bidder)/<dir>/ under src/main/java, where <root> is
  org/rtb/vexing, org/prebid or org/prebid/server (the package was renamed in 2018-02),
  holding at least one .java file and mapped to at least one bidder name in its life.
  The legacy adapter/ and OpenRTB bidder/ packages of one bidder share a directory name
  and so one identity.
- bidder names: the request-facing codes. The primary code is the BIDDER_NAME of the spring
  Configuration class that loads a bidder-config/*.yaml file (the yaml key under `adapters:`
  is only the property path, e.g. key alliancegravity serves code alliance_gravity); where
  no Configuration claims the file, or in src/main/resources/application.yaml (2018-02 to
  2018-12), the yaml key. Aliases are the yaml `aliases` and `deprecated-names`. Before any
  yaml (2017 to 2018-02) names are the literals returned by code() (legacy adapters) and
  name() (OpenRTB bidders) in the module's Adapter/Bidder classes, else the directory names.
- name to module: the bidder package imported by the spring Configuration class whose
  BIDDER_NAME is the name; else a directory equal to the name, case ignored.
- disable/enable rows are not emitted: almost every Java bidder ships `enabled: false`
  by default, so the flag says nothing about a bidder's status.
"""
import os, re, subprocess, sys
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor

import yaml

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from events_core import build

REPO = None
JAVA = "src/main/java"
CONF = "src/main/java/org/prebid/server/spring/config/bidder"
RES = ["src/main/resources/application.yaml", "src/main/resources/bidder-config"]
WATCH = [JAVA + "/org/rtb/vexing/adapter", JAVA + "/org/prebid/adapter", JAVA + "/org/prebid/bidder",
         JAVA + "/org/prebid/server/adapter", JAVA + "/org/prebid/server/bidder", CONF] + RES
MOD_RE = re.compile(r"^src/main/java/org/(?:rtb/vexing|prebid(?:/server)?)/(?:adapter|bidder)/([^/]+)/.+\.java$")
FLAT_RE = re.compile(r"^src/main/java/org/rtb/vexing/adapter/([A-Z]\w*?)Adapter\.java$")
NAME_RE = re.compile(r'BIDDER_NAME\s*=\s*"([^"]+)"')
IMP_RE = re.compile(r"import\s+org\.prebid\.server\.bidder\.([A-Za-z0-9_]+)\.([A-Z]\w*);")

SHARED = {"model"}   # shared value-class package under adapter/ and bidder/, not a bidder
SUCCESSIONS = {
    ("adform", "adf"): "Adform adds an OpenRTB adapter (adf, PR #1288), then removes its original "
                       "adapter and keeps adform as an alias of adf (PR #1596); same case as in Go",
    ("appnexus", "msft"): "Microsoft adds an OpenRTB adapter (msft, PR #4310) alongside its AppNexus "
                          "adapter; Microsoft announced AppNexus adapter retirement for March 2027 "
                          "(PPC Land 2026-12-16, citing a Microsoft post of 2026-12-10)",
}
# 2018-01: the legacy adapter package indexexchange/ was renamed index/ while an OpenRTB
# bidder/index/ already existed; both are Index Exchange.
JOINS = {"index": "indexexchange"}
KNOWN = {}

def git(*args):
    return subprocess.run(["git", "-C", REPO, *args], check=True,
                          capture_output=True, text=True).stdout

class Blobs:
    """Reads blobs through one git cat-file --batch process; caches parsed results by sha."""
    def __init__(self):
        self.p = subprocess.Popen(["git", "-C", REPO, "cat-file", "--batch"],
                                  stdin=subprocess.PIPE, stdout=subprocess.PIPE)
        self.cache = {}
    def read(self, sha):
        self.p.stdin.write((sha + "\n").encode()); self.p.stdin.flush()
        size = int(self.p.stdout.readline().split()[2])
        data = self.p.stdout.read(size); self.p.stdout.read(1)
        return data.decode("utf-8", "replace")
    def parsed(self, sha, fn):
        key = (sha, fn.__name__)
        if key not in self.cache:
            self.cache[key] = fn(self.read(sha))
        return self.cache[key]

def parse_yaml(text):
    """{primary name: (aliases, deprecated names, maintainer domain)} from an adapters: block."""
    try:
        doc = yaml.safe_load(re.sub(r"\$\{[^}]*\}", "x", text)) or {}
    except yaml.YAMLError:
        return None
    out = {}
    ads = doc.get("adapters") if isinstance(doc, dict) else None
    if not isinstance(ads, dict):
        return out
    for k, v in ads.items():
        v = v if isinstance(v, dict) else {}
        al = v.get("aliases") or []
        al = list(al.keys()) if isinstance(al, dict) else (al if isinstance(al, list) else str(al).split(","))
        dep = v.get("deprecated-names") or []
        dep = dep if isinstance(dep, list) else str(dep).split(",")
        mi = v.get("meta-info") or {}
        em = (mi.get("maintainer-email") if isinstance(mi, dict) else None) or ""
        dom = em.rsplit("@", 1)[1].lower() if "@" in str(em) else ""
        out[str(k).lower()] = ([str(a).strip().lower() for a in al if str(a).strip()],
                               [str(a).strip().lower() for a in dep if str(a).strip()], dom)
    return out

GENERIC_RE = re.compile(r"import\s+org\.prebid\.server\.bidder\.GenericBidder;")
PROP_RE = re.compile(r'classpath:/(bidder-config/[^"]+\.ya?ml)')
RET_RE = re.compile(r'String\s+(?:name|code)\(\)\s*\{\s*return\s+"([^"]+)"')

def parse_names(text):
    return [n.lower() for n in RET_RE.findall(text)]

def parse_conf(text):
    """(BIDDER_NAME, bidder package dir, yaml file it loads). Bidders built on the shared
    org.prebid.server.bidder.GenericBidder map to the synthetic module 'generic'."""
    n = NAME_RE.findall(text)
    imps = IMP_RE.findall(text)
    own = [pk for pk, cl in imps if cl.endswith(("Bidder", "Adapter"))]
    rest = [pk for pk, cl in imps if pk != "model"]
    d = (own or rest or [None])[0] or ("generic" if GENERIC_RE.search(text) else None)
    ps = PROP_RE.findall(text)
    return (n[0].lower() if n else None, d, "src/main/resources/" + ps[0] if ps else None)

_B = None
def state_at(c):
    global _B
    if _B is None:
        _B = Blobs()
    tree = git("ls-tree", "-r", c, "--", JAVA, *RES).splitlines()
    dirs, conf_map, ycfg, confs, file_keys = set(), {}, {}, [], {}
    code_of, early = {}, defaultdict(list)   # yaml key -> BIDDER_NAME; pre-yaml dir -> name() literals
    have_yaml = False
    for line in tree:
        meta, path = line.split("\t", 1)
        sha = meta.split()[2]
        m = MOD_RE.match(path)
        if m and m.group(1) not in SHARED:
            dirs.add(m.group(1))
            if path.endswith(("Adapter.java", "Bidder.java")) and "/model/" not in path:
                early[m.group(1)].append(sha)
        elif FLAT_RE.match(path) and FLAT_RE.match(path).group(1) != "Openrtb":  # 2017: RubiconAdapter.java; OpenrtbAdapter is a base class
            dirs.add(FLAT_RE.match(path).group(1).lower())
        elif path == JAVA + "/org/prebid/server/bidder/GenericBidder.java":
            dirs.add("generic")
        if path.startswith(CONF + "/") and path.endswith("Configuration.java"):
            name, d, ps = _B.parsed(sha, parse_conf)
            if d:
                confs.append((name, d, ps))
        if path in RES or (path.startswith(RES[1] + "/") and path.endswith((".yaml", ".yml"))):
            r = _B.parsed(sha, parse_yaml)
            if r:
                have_yaml = True
                ycfg.update(r)
                file_keys[path] = list(r)
    for name, d, ps in confs:
        if ps and ps in file_keys:
            for k in file_keys[ps]:
                conf_map[k] = d
            if name and len(file_keys[ps]) == 1:
                code_of[file_keys[ps][0]] = name
        elif name:
            conf_map.setdefault(name, d)
    lower_dir = {d.lower(): d for d in dirs}
    names, alias_cfg, domain = {}, {}, {}
    if not have_yaml:
        for d in dirs:
            lit = sorted({n for sha in early.get(d, ()) for n in _B.parsed(sha, parse_names)})
            for n in lit or [d.lower()]:
                names[n] = d
    for k, (al, dep, dom) in ycfg.items():
        d = conf_map.get(k) or lower_dir.get(k)
        if d is None:
            continue
        pk = code_of.get(k, k)
        names[pk] = d
        if dom:
            domain[pk] = dom
        for a in al + dep:
            if a != pk:
                alias_cfg[a] = pk
    return sorted(dirs), names, alias_cfg, [], domain

def renames(c):
    out = git("diff", "-M50%", "--name-status", "--diff-filter=R", f"{c}^", c, "--", JAVA)
    votes = defaultdict(lambda: defaultdict(int))
    for line in out.splitlines():
        parts = line.split("\t")
        if len(parts) != 3:
            continue
        a, b = MOD_RE.match(parts[1]), MOD_RE.match(parts[2])
        if a and b and a.group(1) != b.group(1):
            votes[a.group(1)][b.group(1)] += 1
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
        states = dict(ex.map(work, [c for c, _, _ in commits], chunksize=32))
    build(commits, states, renames, outdir, "pbs-java", "pbs-java",
          lambda d: f"src/main/java/org/prebid/server/bidder/{d}",
          lambda n: f"src/main/resources/bidder-config/{n}.yaml", KNOWN, SUCCESSIONS, JOINS)

if __name__ == "__main__":
    main()
