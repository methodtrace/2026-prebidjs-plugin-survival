"""Did publishers still name the bidder in ads.txt when Prebid.js removed its adapter?

An ads.txt file is a publisher's public list of the systems allowed to sell its ads. A listing shows
that the publisher still named the bidder. It does not show that the bidder was trading, because
publishers seldom delete old lines.

Sites: Alexa's archived rankings, Top/News (captured 2020-03-06) and Top/Sports (captured 2019-10-25),
top 50 each, less sites with no advertising and pages that share another site's ads.txt. For each site
the Internet Archive capture nearest the release day was read. A capture counts for a release only when
it was taken on the release day or in the WINDOW days before it, so that nothing published after the
removal can enter, and when it names at least three ad systems. Sports sites were read for 1.0 and 3.0 only.

Rule: a site lists a bidder when the name part of an ad-system domain equals the bidder code (criteo,
criteo.com).

Usage, from the repo root:
  python3 code/ecosystems/ads_txt_listing.py parse NEWS.jsonl... -- SPORTS.jsonl...   raw captures -> listings.csv
  python3 code/ecosystems/ads_txt_listing.py                                          the comparison
Writes data/ecosystems/ads-txt/{listings,removed-adapters}.csv and prints the tables.
"""
import csv
import datetime as dt
import json
import random
import re
import sys

sys.path[:0] = ["code/ecosystems", "code/analysis"]
DIR = "data/ecosystems/ads-txt/"
WINDOW = 200
RELEASES = {"377c4c21f": ("1.0", "20171207"), "2cd86073a": ("3.0", "20191211"), "412277f72": ("5.0", "20210610")}
LINE = re.compile(r"^\s*([a-z0-9][a-z0-9.-]*\.[a-z]{2,})\s*[,;\t ]\s*[^,]+,\s*(direct|reseller)\b", re.I)


def parse(args):
    cut = args.index("--")
    out = []
    for group, files in (("news", args[:cut]), ("sports", args[cut + 1:])):
        for f in files:
            for line in open(f):
                d = json.loads(line)
                want, site = re.search(r"/web/(\d{8})\d*id_/(?:https?://)?(?:www\.)?([^/]+)/", d["url"]).groups()
                if d["status"] != "completed":
                    raise SystemExit(f"unfinished lookup: {d['url']}")
                c = json.loads(d["content"])
                meta = c.get("metadata", {})
                got = re.search(r"/web/(\d{8})", meta.get("url", ""))
                doms = sorted({m.group(1).lower() for x in (c.get("rawHtml") or "").splitlines() if (m := LINE.match(x))})
                out.append([want, group, site, got.group(1) if got else "", meta.get("statusCode", ""), len(doms), " ".join(doms)])
    out.sort()
    with open(DIR + "listings.csv", "w", newline="") as fh:
        w = csv.writer(fh, lineterminator="\n")
        w.writerow("requested_date site_list site captured_date http_status ad_systems ad_system_domains".split())
        w.writerows(out)


def day(s):
    return dt.datetime.strptime(s, "%Y%m%d")


def panel(rows, want):
    return {r["site"]: set(r["ad_system_domains"].split()) for r in rows
            if r["requested_date"] == want and r["captured_date"] and int(r["ad_systems"]) >= 3
            and 0 <= (day(want) - day(r["captured_date"])).days <= WINDOW}


def squash(s):
    return re.sub(r"[^a-z0-9]", "", s.lower())


def owner_name(domain):
    p = domain.split(".")
    return squash(p[-3] if len(p) > 2 and p[-2] in ("co", "com") else p[-2])


def compare():
    import comparison_stats as S
    rows = list(csv.DictReader(open(DIR + "listings.csv")))
    code = {r["adapter_id"]: r["bidder_code"] for r in csv.DictReader(open("data/ecosystems/pbjs-pbs-presence.csv"))}
    panels = {rel: panel(rows, want) for rel, want in RELEASES.values()}

    def named(adapter, doms):
        return any(owner_name(d) == squash(code.get(adapter, adapter)) for d in doms)

    out = []
    for m in S.curated_prebid("pbjs"):
        for x in m["ex"]:
            rel = RELEASES.get(x[2][:9], (None,))[0]
            if rel:
                n = sum(named(m["key"], s) for s in panels[rel].values())
                out.append((rel, m["key"], n, len(panels[rel]), int(x[1] is not None)))
    out.sort()
    with open(DIR + "removed-adapters.csv", "w", newline="") as fh:
        w = csv.writer(fh, lineterminator="\n")
        w.writerow("release adapter sites_listing_name sites_read returned".split())
        w.writerows(out)

    print("sites read:", {k: len(v) for k, v in panels.items()})
    for rel in ("1.0", "3.0", "5.0", "all"):
        s = [r for r in out if rel in (r[0], "all")]
        yes, no = [r[4] for r in s if r[2]], [r[4] for r in s if not r[2]]
        print(f"  {rel:4} listed {sum(yes)}/{len(yes)}, not listed {sum(no)}/{len(no)}")
    # shuffle returns among the adapters of each release
    rng, hit, B = random.Random(22), 0, 20000
    obs = sum(r[4] for r in out if r[2])
    strata = [[r for r in out if r[0] == rel] for rel in ("1.0", "3.0", "5.0")]
    parts = [([r[4] for r in s], sum(r[2] > 0 for r in s)) for s in strata]
    mean = sum(sum(y) * k / len(y) for y, k in parts)
    for _ in range(B):
        hit += abs(sum(sum(rng.sample(y, k)) for y, k in parts) - mean) >= abs(obs - mean) - 1e-9
    print(f"returns among listed {obs}, expected {mean:.1f}, two-sided permutation p = {hit / B:.3f}")
    print("same sites at the next release (sites captured in both windows)")
    for a, b in (("1.0", "3.0"), ("3.0", "5.0")):
        both = sorted(set(panels[a]) & set(panels[b]))
        for ret in (1, 0):
            ks = [r[1] for r in out if r[0] == a and r[4] == ret]
            n = [sum(named(k, panels[p][s]) for k in ks for s in both) for p in (a, b)]
            print(f"  {a} to {b}, {len(both)} sites, {'returned' if ret else 'not returned'} {len(ks)}: listings {n[0]} -> {n[1]}")


if __name__ == "__main__":
    parse(sys.argv[2:]) if sys.argv[1:2] == ["parse"] else compare()
