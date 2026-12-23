"""When did Prebid.js adapters meet a rule: before the release that enforced it, or after being deleted for it?

Usage: python3 code/ecosystems/pbjs_rule_compliance.py <bare clone of prebid/Prebid.js>

A group is every adapter on the main line that broke the rule when it was announced. Nobody leaves the group:
an adapter that is deleted stays in the denominator. Each one is read at three commits, the parent of the
release merge, the merge itself, and the last first-parent commit 365 days after the merge date.
Reading is a text match on the adapter file with comments taken out. It shows that the code mentions the field
or no longer calls the function, not that the feature works.

3.0  calls none of six functions listed in issue 4118 (26 August 2019). A function of the same name that the
     adapter defines for itself does not count, and neither does loadExternalScript, which 3.0 kept
5.0  mentions advertiserDomains, asked for in issue 5966 (12 November 2020). The second group is the adapters
     listed by name in issue 6650 (23 April 2021), data/ecosystems/rule-compliance/named-april-2021.csv

A few adapters hand on a metadata object from their server that could carry the domains without naming the
field. They count as missing the 5.0 rule, and the last column marks them.

Writes data/ecosystems/rule-compliance/adapters.csv and summary.csv.
"""
import collections, csv, datetime as dt, os, re, subprocess, sys
from concurrent.futures import ThreadPoolExecutor

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
OUT = os.path.join(ROOT, "data", "ecosystems", "rule-compliance")
PATH = re.compile(r"^modules/(.+?)BidAdapter(?:\.[jt]sx?|/index\.[jt]sx?)$")
OLD = ("getTopWindowLocation", "getTopFrameReferrer", "getAncestorOrigins", "getTopWindowUrl", "getTopWindowReferrer", "loadScript")
META = re.compile(r"""['"]?meta['"]?\s*[:=]\s*(?:\w+\.)+meta\b""")
V3, V5 = "2cd86073a0925bb77ade312807cd44d2edc212a2", "412277f72b97cab72644cb4a009f58067a165899"


def git(*a, data=None):
    return subprocess.run(["git", "-C", CLONE, *a], input=data, capture_output=True, check=True).stdout


def at(day):
    return git("rev-list", "-1", "--first-parent", f"--before={day}T00:00:00Z", "HEAD").decode().strip()


def adapters(commit):
    """Adapter name -> source text without comments, at one commit."""
    files = [l.split() for l in git("ls-tree", "-r", commit, "modules").decode().splitlines()]
    files = [(PATH.match(f[3])[1], f[2]) for f in files if PATH.match(f[3])]
    raw, out, i = git("cat-file", "--batch", data="".join(b + "\n" for _, b in files).encode()), {}, 0
    for name, _ in files:
        j = raw.index(b"\n", i)
        size = int(raw[i:j].split()[2])
        text = raw[j + 1:j + 1 + size].decode("utf8", "replace")
        out[name] = re.sub(r"(?m)^\s*//.*$", "", re.sub(r"/\*.*?\*/", "", text, flags=re.S))
        i = j + 2 + size
    return out


def calls_old(text):
    """True if the adapter uses one of the dropped functions from Prebid's own code."""
    for f in OLD:
        if not re.search(rf"\b{f}\b", text):
            continue
        own = re.search(rf"function\s+{f}\b|\b(?:const|let|var)\s+{f}\s*=", text)
        if not own or re.search(rf"\b(?:utils|adloader)\.{f}\b|import[^;]*\b{f}\b[^;]*from", text):
            return True
    return False


def state(tree, name, ok):
    return "absent" if name not in tree else "meets" if ok(tree[name]) else "misses"


def main():
    named = {r["adapter"] for r in csv.DictReader(open(os.path.join(OUT, "named-april-2021.csv")))}
    no_old, domains = (lambda t: not calls_old(t)), (lambda t: "advertiserDomains" in t)
    rules = [("3.0 dropped functions", "2019-08-26", V3, no_old, None),
             ("5.0 advertiser domains", "2020-11-12", V5, domains, None),
             ("5.0 advertiser domains, named in April", "2021-04-23", V5, domains, named)]
    rows, summary = [], []
    for rule, notice, merge, ok, only in rules:
        day = dt.date.fromisoformat(git("show", "-s", "--format=%cs", merge).decode().strip())
        with ThreadPoolExecutor(os.cpu_count()) as ex:
            start, eve, done, year = ex.map(adapters, [at(notice), merge + "^", merge, at(day + dt.timedelta(365))])
        c = collections.Counter()
        group = sorted(n for n in start if not ok(start[n]) and (only is None or n in only))
        for n in group:
            e, d, y = state(eve, n, ok), state(done, n, ok), state(year, n, ok)
            deleted = e != "absent" and d == "absent"
            passes = y == "misses" and ok is domains and bool(META.search(year[n]))
            rows.append([rule, n, notice, day, e, int(deleted), y, int(passes)])
            c["kept throughout, misses a year later"] += y == "misses" and not deleted
            c["kept, misses, hands on server metadata"] += passes and not deleted
            c["met by the merge"] += e == "meets"
            c["deleted in the merge"] += deleted
            c["deleted, back within a year"] += deleted and y != "absent"
            c["deleted, back and meets"] += deleted and y == "meets"
            c["meets a year later"] += y == "meets"
            c["in the tree a year later, misses"] += y == "misses"
            c["absent a year later"] += y == "absent"
        summary.append({"rule": rule, "notice": notice, "merge": day, "adapters": len(group), **c})
    with open(os.path.join(OUT, "adapters.csv"), "w", newline="") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(["rule", "adapter", "notice", "merge", "eve_of_merge", "deleted_in_merge", "one_year_after", "hands_on_server_metadata"])
        w.writerows(rows)
    with open(os.path.join(OUT, "summary.csv"), "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(summary[0]), lineterminator="\n")
        w.writeheader()
        w.writerows(summary)


if __name__ == "__main__":
    CLONE = sys.argv[1]
    main()
