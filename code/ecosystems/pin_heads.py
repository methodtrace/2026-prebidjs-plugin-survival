"""Pin the head commit of each repository and check it against the raw screen.

For each ecosystem: the latest first-parent commit on the screened branch that is no later than 2026-12-21
17:55 UTC and carries the head date in screen-modules.csv. The module set of its tree must equal the set the
screen reports as live. In a busy repository it can be a few commits later than the clone the screen read.
Prebid.js has a second row, the head of the curated event table. The Apache Camel row is the last first-parent
commit of 2026-12-20 UTC, whose tree holds the 512 keys that camel-modules.csv reports live. It is not
written by this script.

Fetches commits and trees only. Writes data/ecosystems/screen/heads.csv
Usage: python3 code/ecosystems/pin_heads.py <empty work folder>
"""
import csv, datetime as dt, os, re, subprocess, sys
from concurrent.futures import ThreadPoolExecutor

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
CUT = dt.datetime(2026, 12, 21, 17, 55, tzinfo=dt.timezone.utc)
CURATED_PBJS = "3ecf139227c4d70ceb118cfa8d592ba4ff002ced"
REPO = {"prebid.js": "prebid/Prebid.js", "pbs-go": "prebid/prebid-server",
        "otel": "open-telemetry/opentelemetry-collector-contrib", "telegraf": "influxdata/telegraf",
        "home-assistant": "home-assistant/core", "activemerchant": "activemerchant/active_merchant",
        "superset": "apache/superset", "authjs": "nextauthjs/next-auth",
        "segment": "segmentio/analytics.js-integrations", "rudderstack": "rudderlabs/rudder-transformer",
        "n8n": "n8n-io/n8n", "airbyte": "airbytehq/airbyte", "llamaindex": "run-llama/llama_index",
        "langchain": "langchain-ai/langchain", "coreboot": "coreboot/coreboot", "u-boot": "u-boot/u-boot"}


def git(d, *a):
    p = subprocess.run(["git", "-C", d, *a], capture_output=True, text=True, errors="replace")
    if p.returncode:
        raise RuntimeError(f"{d}: {p.stderr[-300:]}")
    return p.stdout


def specs():
    out = {}
    with open(os.path.join(ROOT, "code", "ecosystems", "screen_specs.sh")) as f:
        for line in f:
            m = re.match(r'\s*"([^=]+)=[^|]+\|([^|]+)\|(.*)"\s*$', line)
            if m:
                out[m[1]] = (m[2], m[3])
    return out


def live_sets():
    out = {}
    with open(os.path.join(ROOT, "data", "ecosystems", "screen", "screen-modules.csv"), newline="") as f:
        for r in csv.DictReader(f):
            s = out.setdefault(r["ecosystem"], (set(), r["head_date"]))[0]
            if r["live_at_head"] == "1":
                s.add(r["module"])
    return out


def tree_modules(d, commit, rx):
    git(d, "fetch", "-q", "--no-tags", "--depth=1", "--filter=blob:none", "o", commit)
    ms = (re.match(rx, p) for p in git(d, "ls-tree", "-r", "--name-only", commit).splitlines())
    return {next(g for g in m.groups() if g).lower().replace("-", "_") for m in ms if m}


def pin(eco, work, spec, live, day):
    d = os.path.join(work, eco)
    subprocess.run(["git", "init", "-q", "--bare", d], check=True)
    git(d, "remote", "add", "o", f"https://github.com/{REPO[eco]}")
    ref, rx = spec
    since = (dt.date.fromisoformat(day) - dt.timedelta(days=3)).isoformat()
    git(d, "fetch", "-q", "--no-tags", "--filter=tree:0", f"--shallow-since={since}", "o", ref)
    log = [line.split("\t") for line in git(d, "log", "--first-parent", "--format=%H\t%cI", "FETCH_HEAD").splitlines()]
    commit, when = next(c for c in log if dt.datetime.fromisoformat(c[1]) <= CUT and c[1][:10] == day)
    rows = [("raw and curated", commit, when)]
    if eco == "prebid.js":
        rows = [("raw", commit, when), ("curated", CURATED_PBJS, dict(log).get(CURATED_PBJS, ""))]
    out = []
    for table, c, w in rows:
        mods = tree_modules(d, c, rx)
        out.append(dict(ecosystem=eco, repository=REPO[eco], table=table, commit=c, committed=w, modules=len(mods),
                        matches_screen=int(mods == live)))
    return out


def main():
    work, sp, lv = sys.argv[1], specs(), live_sets()
    with ThreadPoolExecutor(4) as pool:
        res = list(pool.map(lambda e: pin(e, work, sp[e], *lv[e]), REPO))
    rows = [r for rs in res for r in rs]
    with open(os.path.join(ROOT, "data", "ecosystems", "screen", "heads.csv"), "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]), lineterminator="\n")
        w.writeheader()
        w.writerows(rows)
    bad = [r["ecosystem"] for r in rows if not r["matches_screen"]]
    print(f"{len(rows)} rows, not matching: {bad or 'none'}")


if __name__ == "__main__":
    main()
