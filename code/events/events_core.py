"""Shared event engine for the adapter event tables (Prebid Server Go and Java).

build() turns per-commit states into event rows, the per-adapter summary, succession
candidates and the unregistered-directory list. Rules: data/events/README.md.
"""
import csv, os, re
from collections import defaultdict


def build(commits, states, renames, outdir, platform, prefix, mp, cp, known, successions, joins=None):
    """commits: [(sha, date, subject)] first-parent, oldest first.
    states[sha] = (dirs, names{name: dir}, alias_cfg{name: parent name}, disabled, domain{name: d}).
    renames(sha) -> {old_dir: new_dir}. mp(dir) -> module path; cp(name) -> config path.
    joins: {dir: adapter_id} for a second directory that belongs to an existing identity
    (curated; a module with two live directories enters and exits once)."""
    joins = joins or {}
    lineage = {}      # dir -> adapter_id
    primary = {}      # adapter_id -> current primary name
    events = []
    prev_dirs, prev_names, prev_dis = set(), {}, set()
    prev_raw = {}     # last commit's names before aliases were folded in (declared codes)
    unregistered_seen = defaultdict(list)
    name_domain = {}   # bidder name -> maintainer email domain, last seen
    last_exit = {}

    def ev(c, date, subj, event, aid, name, path, method, prev="", alias_of="", note=""):
        m = re.findall(r"\(#(\d+)\)", subj)
        events.append(dict(platform=platform, adapter_id=aid, name=name, event=event,
                           date=date, commit=c, pr=m[-1] if m else "", path=path,
                           prev_name=prev, alias_of=alias_of, method=method, note=note))

    for c, date, subj in commits:
        dirs, names, alias_cfg, dis, dom = states[c]
        raw = dict(names)
        name_domain.update(dom)
        dirs = set(dirs)
        # resolve config aliases onto the parent's module
        names = dict(names)
        for n, parent in alias_cfg.items():
            d = names.get(parent)
            if d:
                names.setdefault(n, d)
        dis = set(dis)
        registered_dirs = set(names.values())
        live = dirs & (registered_dirs | set(lineage))
        added, removed = live - prev_dirs, prev_dirs - live
        rn = renames(c) if added and removed else {}
        dir_renamed = {}   # adapter_id -> (old dir, new dir)
        for old, new in rn.items():
            if old in removed and new in added:
                aid = lineage[old]
                lineage[new] = aid
                dir_renamed[aid] = (old, new)
                removed.discard(old); added.discard(new)
        # code replaced in one commit without a git -M match: the old module's primary code
        # now belongs to a module that enters in the same commit (Java valueimpression to
        # apacdex, #1685, 40% similar). Same identity, as for a git -M rename.
        by_config = set()
        for old in sorted(removed):
            aid = lineage[old]
            new = names.get(primary.get(aid, ""))
            if new in added and new not in lineage:
                lineage[new] = aid
                dir_renamed[aid] = (old, new)
                by_config.add(aid)
                removed.discard(old); added.discard(new)
        for d in sorted(added):
            if d not in lineage and joins.get(d) in primary:
                lineage[d] = joins[d]
            if d in lineage and any(lineage.get(x) == lineage[d] for x in (live - added) | (added - {d})
                                    if x in lineage and x != d and x not in removed):
                continue  # another directory of this identity is already live
            if d not in lineage:
                first = sorted(n for n, x in names.items() if x == d)
                own = [n for n in first if n == d.lower()]
                aid = (own or first or [d.lower()])[0]
                lineage[d] = aid
                primary[aid] = aid
                ev(c, date, subj, "add", aid, aid, mp(d), "presence")
            else:
                aid = lineage[d]
                cur = sorted(n for n, x in names.items() if x == d)
                note = f"re-entry; last exit {last_exit.get(aid, '')}"
                if cur and primary.get(aid) not in cur:
                    pick = ([n for n in cur if n == d.lower()] or cur)[0]
                    note += f"; bidder code {primary.get(aid)} -> {pick}"
                    primary[aid] = pick
                ev(c, date, subj, "add", aid, primary.get(aid, aid), mp(d), "presence", note=note)
        for d in sorted(removed):
            aid = lineage[d]
            if any(lineage.get(x) == aid for x in live):
                continue  # identity lives on in another directory
            last_exit[aid] = date
            p = primary.get(aid, aid)
            host = names.get(p)
            host_id = lineage.get(host) if host in live else None
            if host_id and host_id != aid:
                ev(c, date, subj, "delete", aid, p, mp(d), "presence", alias_of=host_id,
                   note=f"absorbed: code removed, bidder code {p} continues as alias of {host_id}")
            else:
                ev(c, date, subj, "delete", aid, p, mp(d), "presence")
        # bidder names
        def mod(n, table):
            d = table.get(n)
            return lineage.get(d) if d else None
        gone = {n for n in prev_names if n not in names or mod(n, names) != mod(n, prev_names)}
        new = {n for n in names if n not in prev_names or mod(n, names) != mod(n, prev_names)}
        live_ids = {lineage[d] for d in live}
        # primary-name changes on modules that live on (with or without a directory rename)
        for aid in sorted(live_ids):
            p = primary.get(aid)
            if aid in dir_renamed and p in names and mod(p, names) == aid:
                nw_l = dir_renamed[aid][1].lower()
                if nw_l != p and nw_l in names and mod(nw_l, names) == aid:
                    o, nw = dir_renamed[aid]
                    was_alias = nw_l in prev_names and mod(nw_l, prev_names) == aid
                    primary[aid] = nw_l
                    new.discard(nw_l)
                    if was_alias:
                        ev(c, date, subj, "alias_delete", aid, nw_l, mp(nw), "config",
                           alias_of=aid, note="alias promoted to primary code")
                    ev(c, date, subj, "rename", aid, nw_l, mp(nw), "config" if aid in by_config else "git-M",
                       prev=p, note=f"directory {o} -> {nw}; bidder code {p} -> {nw_l}; {p} kept as alias"
                       + ("; code replaced in the same commit, below the git -M threshold" if aid in by_config else ""))
                    ev(c, date, subj, "alias_add", aid, p, mp(nw), "config",
                       alias_of=aid, note="former primary code kept as alias")
                    continue
            if (p in alias_cfg and p not in raw and p in prev_raw and mod(p, prev_raw) == aid
                    and mod(p, names) == aid):
                # the declared code changed and the old one stays as an alias of the new one
                # (Java emx_digital -> emxdigital, #4590): a rename, as when the old code goes
                cand = sorted(n for n, d in raw.items() if lineage.get(d) == aid)
                if cand:
                    d_now = raw[cand[0]]
                    pick = ([n for n in cand if n in new] or [n for n in cand if n == d_now.lower()] or cand)[0]
                    primary[aid] = pick
                    new.discard(pick)
                    if pick in prev_names and mod(pick, prev_names) == aid:
                        ev(c, date, subj, "alias_delete", aid, pick, mp(raw[pick]), "config",
                           alias_of=aid, note="alias promoted to primary code")
                    ev(c, date, subj, "rename", aid, pick, mp(raw[pick]), "config", prev=p,
                       note=f"bidder code {p} -> {pick}; {p} kept as alias")
                    ev(c, date, subj, "alias_add", aid, p, mp(raw[pick]), "config",
                       alias_of=aid, note="former primary code kept as alias")
                    continue
            if p in names and mod(p, names) == aid:
                # a directory move that keeps the bidder code is no event (same rule as pbjs)
                continue
            cand = sorted(n for n, d in names.items() if lineage.get(d) == aid)
            if not cand:
                continue
            fresh = [n for n in cand if n in new]
            d_now = names[cand[0]]
            pick = ([n for n in fresh if n == d_now.lower()] or fresh or
                    [n for n in cand if n == d_now.lower()] or cand)[0]
            primary[aid] = pick
            new.discard(pick)
            gone.discard(p)
            if aid in dir_renamed:
                o, nw = dir_renamed[aid]
                note, method = f"directory {o} -> {nw}; bidder code {p} -> {pick}", "config" if aid in by_config else "git-M"
            elif pick in fresh:
                note, method = f"bidder code {p} -> {pick}", "config"
            else:
                note, method = f"primary code {p} dropped; existing alias {pick} becomes primary", "config"
            if pick in prev_names and mod(pick, prev_names) == aid:
                ev(c, date, subj, "alias_delete", aid, pick, mp(names[pick]), "config",
                   alias_of=aid, note="alias promoted to primary code")
            ev(c, date, subj, "rename", aid, pick, mp(names[pick]), method,
               prev=p or "", note=note)
            if p in names and mod(p, names) == aid:
                ev(c, date, subj, "alias_add", aid, p, mp(names[p]), "config",
                   alias_of=aid, note="former primary code kept as alias")
        for n in sorted(gone):
            aid = mod(n, prev_names)
            if aid is None:
                continue
            if primary.get(aid) == n:
                continue  # primary name removed with its module: covered by delete
            moved = mod(n, names)
            ev(c, date, subj, "alias_delete", aid, n, mp(prev_names[n]), "config",
               alias_of=aid, note=(f"moved to {moved}" if moved else
                                   "" if prev_names[n] in live else "parent module removed"))
        for n in sorted(new):
            aid = mod(n, names)
            if aid is None or primary.get(aid) == n:
                continue
            form = "yaml aliasOf" if n in alias_cfg else "code registration"
            ev(c, date, subj, "alias_add", aid, n, mp(names[n]), "config",
               alias_of=aid, note=form)
        for n in sorted(dis - prev_dis):
            aid = mod(n, names)
            if aid:
                ev(c, date, subj, "disable", aid, n, cp(n), "config",
                   note=known.get(c[:9], ""))
        for n in sorted(prev_dis - dis):
            aid = mod(n, names) or mod(n, prev_names)
            if aid and n in names:
                ev(c, date, subj, "enable", aid, n, cp(n), "config")
        for d in dirs - live:
            unregistered_seen[d].append(date)
        prev_dirs, prev_names, prev_dis, prev_raw = live, names, dis, raw

    # Succession: a firm replaces its own adapter with a new module (not a rename,
    # not an alias). Events come only from the curated successions list; pairs of
    # lineages sharing a maintainer email domain are written out as candidates to check.
    GENERIC = {"gmail.com", "prebid.org", "outlook.com", "yahoo.com", "hotmail.com"}
    def dom_of(aid):
        return name_domain.get(primary.get(aid, aid)) or name_domain.get(aid)
    adds, dels = {}, {}
    for e in events:
        if e["event"] == "add":
            adds.setdefault(e["adapter_id"], e)
        if e["event"] == "delete":
            dels[e["adapter_id"]] = e
    live_ids_head = {lineage[d] for d in prev_dirs}
    for (old, new), why in successions.items():
        eb = adds[new]
        st = "predecessor still present at head" if old in live_ids_head else \
             f"predecessor deleted {dels[old]['date']}"
        ev(eb["commit"], eb["date"], "", "succession", new, primary.get(new, new), eb["path"],
           "curated", prev=old, note=f"{why}; {st}")
        events[-1]["pr"] = eb["pr"]
    by_dom = defaultdict(list)
    for aid in adds:
        d = dom_of(aid)
        if d and d not in GENERIC:
            by_dom[d].append(aid)
    cand = []
    for d, ids in sorted(by_dom.items()):
        for a in ids:
            for b in ids:
                if adds[a]["date"] < adds[b]["date"] or (adds[a]["date"] == adds[b]["date"] and a < b):
                    cand.append((d, a, adds[a]["date"], dels[a]["date"] if a in dels and a not in live_ids_head else "",
                                 b, adds[b]["date"], "curated" if (a, b) in successions else ""))
    # order: commit order, and within a commit removals before renames before additions,
    # so that replaying the rows reproduces the set of live names
    seq = {c: i for i, (c, _, _) in enumerate(commits)}
    pri = {"delete": 0, "alias_delete": 0, "rename": 1, "add": 2, "alias_add": 2}
    events.sort(key=lambda x: (seq[x["commit"]], pri.get(x["event"], 3)))

    os.makedirs(outdir, exist_ok=True)
    cols = ["platform", "adapter_id", "name", "event", "date", "commit", "pr", "path",
            "prev_name", "alias_of", "method", "note"]
    with open(os.path.join(outdir, prefix + "-events.csv"), "w", newline="") as f:
        w = csv.DictWriter(f, cols); w.writeheader(); w.writerows(events)
    # per-adapter summary
    summ = {}
    for e in events:
        s = summ.setdefault(e["adapter_id"], dict(platform=platform, adapter_id=e["adapter_id"],
                            first_add="", last_delete="", present_at_head="", n_renames=0,
                            n_aliases=0, names=set(), n_entries=0))
        s["names"].add(e["name"])
        if e["event"] == "add":
            s["n_entries"] += 1
            if not s["first_add"]:
                s["first_add"] = e["date"]
        if e["event"] == "delete":
            s["last_delete"] = e["date"]
        if e["event"] == "rename":
            s["n_renames"] += 1
        if e["event"] == "alias_add":
            s["n_aliases"] += 1
    live_ids = {lineage[d] for d in prev_dirs}
    for aid, s in summ.items():
        s["present_at_head"] = 1 if aid in live_ids else 0
        if s["present_at_head"]:
            s["last_delete"] = ""
        s["names"] = ";".join(sorted(s["names"]))
        s["maintainer_domain"] = dom_of(aid) or ""
    with open(os.path.join(outdir, prefix + "-adapters.csv"), "w", newline="") as f:
        w = csv.DictWriter(f, ["platform", "adapter_id", "first_add", "last_delete",
                               "present_at_head", "n_renames", "n_aliases", "names",
                               "n_entries", "maintainer_domain"])
        w.writeheader(); w.writerows(sorted(summ.values(), key=lambda s: s["adapter_id"]))
    with open(os.path.join(outdir, prefix + "-succession-candidates.tsv"), "w") as f:
        f.write("maintainer_domain\tearlier\tearlier_add\tearlier_delete\tlater\tlater_add\tstatus\n")
        for r in cand:
            f.write("\t".join(r) + "\n")
    with open(os.path.join(outdir, prefix + "-unregistered.tsv"), "w") as f:
        f.write("dir\tfirst_seen\tlast_seen\tcommits\n")
        for d, ds in sorted(unregistered_seen.items()):
            f.write(f"{d}\t{ds[0]}\t{ds[-1]}\t{len(ds)}\n")
    print(f"commits walked: {len(commits)}; events: {len(events)}; "
          f"modules at head: {len(prev_dirs)}; names at head: {len(prev_names)}")

