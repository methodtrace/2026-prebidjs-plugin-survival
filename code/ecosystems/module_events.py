"""Module event tables for the comparison ecosystems (OpenTelemetry Collector contrib, Telegraf).

Same schema as data/events/ (platform, adapter_id, name, event, date, commit, pr, path, prev_name,
alias_of, method, note), so code/analysis/ can read the tables later. adapter_id here is the module
identity (kind/name).

Usage: python3 code/ecosystems/module_events.py <otel|telegraf> <bare clone> <out dir>
"""
import csv, os, re, subprocess, sys
from collections import Counter, defaultdict

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ecosystems_config as cfgmod


def git(repo, *args):
    return subprocess.run(["git", "-C", repo, *args], capture_output=True, text=True, check=True).stdout


def commits_ad(repo, ref):
    """First-parent commits oldest first, each with its A/D file list (no rename detection)."""
    out = git(repo, "log", "--first-parent", "--diff-merges=first-parent", "--no-renames",
              "--diff-filter=AD", "--name-status", "--reverse", "--format=%x01%H%x02%cI%x02%s", ref)
    for block in out.split("\x01")[1:]:
        head, *rest = block.split("\n")
        sha, date, subj = head.split("\x02", 2)
        files = []
        for line in rest:
            if line.strip():
                st, path = line.split("\t", 1)
                files.append((st, path))
        yield sha, date, subj, files


def main():
    eco, repo, outdir = sys.argv[1:4]
    C = cfgmod.CONFIG[eco]
    os.makedirs(outdir, exist_ok=True)
    head = git(repo, "rev-parse", C["ref"]).strip()
    count = Counter()          # module key -> counted files present
    is_component = set()       # module keys that ever held a component marker at their root
    live = set()
    identity = {}              # module key -> identity (module id at first entry)
    last_exit = {}             # identity -> date of last exit
    events = []
    pending = []               # (sha, date, subj, entered keys, exited keys) for rename linking
    renames = C["renames"]     # curated: {(old key, new key): note}
    artifacts = C["artifacts"]  # curated: {(key, exit date): note}

    def pr_of(subj):
        m = re.findall(r"\(#(\d+)\)", subj)
        return m[-1] if m else ""

    def ev(sha, date, subj, event, aid, name, path, method, prev="", note=""):
        events.append(dict(platform=C["platform"], adapter_id=aid, name=name, event=event,
                           date=date[:10], commit=sha, pr=pr_of(subj), path=path, prev_name=prev,
                           alias_of="", method=method, note=note, subject=subj))

    for sha, date, subj, files in commits_ad(repo, C["ref"]):
        touched = set()
        for st, path in files:
            k = C["key"](path)
            if not k:
                continue
            key, rel = k
            if C["marker"](rel):
                is_component.add(key)
            if C["counts"](rel):
                count[key] += 1 if st == "A" else -1
                touched.add(key)
        entered = sorted(k for k in touched if count[k] > 0 and k not in live and k not in C["exclude"])
        exited = sorted(k for k in touched if count[k] <= 0 and k in live)
        # renames in one commit: curated pair, or an automatic pair of the same kind when the subject says so
        linked = {}
        for old in exited:
            for new in entered:
                if (old, new) in renames or (
                        old.split("/")[0] == new.split("/")[0] and len(exited) == 1 and len(entered) == 1
                        and re.search(r"renam|\bmove|migrat", subj, re.I)):
                    linked[old] = new
        for old, new in linked.items():
            aid = identity[old]
            identity[new] = aid
            live.discard(old); live.add(new)
            ev(sha, date, subj, "rename", aid, new, new, "curated" if (old, new) in renames else "same-commit",
               prev=old, note=renames.get((old, new), "same commit, subject names a rename or move"))
        for k in exited:
            if k in linked:
                continue
            live.discard(k)
            aid = identity[k]
            last_exit[aid] = date[:10]
            ev(sha, date, subj, "delete", aid, k, k, "presence", note=artifacts.get((k, date[:10]), ""))
        for k in entered:
            if k in linked.values():
                continue
            live.add(k)
            # cross-commit rename: the new key continues an identity that exited earlier
            src = [o for (o, n) in renames if n == k and o in identity]
            if src and identity[src[0]] in last_exit:
                aid = identity[src[0]]
                identity[k] = aid
                ev(sha, date, subj, "rename", aid, k, k, "curated", prev=src[0], note=renames[(src[0], k)])
                continue
            aid = identity.setdefault(k, k)
            if (k, date[:10]) in C.get("new_identity", {}) or any(identity.get(o) == aid for o in live if o != k):
                # the old key comes back while its identity lives on under a renamed key
                # (stackdriverexporter re-added as a deprecated wrapper of googlecloudexporter), or a curated
                # reuse of an old name by unrelated new code (C["new_identity"]): new identity
                n = 2
                while f"{k}#{n}" in identity.values():
                    n += 1
                aid = identity[k] = f"{k}#{n}"
            note = f"re-entry; last exit {last_exit[aid]}" if aid in last_exit else ""
            ev(sha, date, subj, "add", aid, k, k, "presence", note=note)

    # keep components only: an identity counts if one of its keys ever held a marker at its root
    comp_ids = {e["adapter_id"] for e in events if e["name"] in is_component}
    rows = [e for e in events if e["adapter_id"] in comp_ids]
    dropped = sorted({e["adapter_id"] for e in events} - comp_ids)

    fields = ["platform", "adapter_id", "name", "event", "date", "commit", "pr", "path", "prev_name",
              "alias_of", "method", "note"]
    with open(os.path.join(outdir, f"{C['platform']}-events.csv"), "w", newline="") as f:
        w = csv.DictWriter(f, fields, extrasaction="ignore"); w.writeheader(); w.writerows(rows)
    # per-module table
    per = defaultdict(list)
    for e in rows:
        per[e["adapter_id"]].append(e)
    live_ids = {identity[k] for k in live} & comp_ids
    with open(os.path.join(outdir, f"{C['platform']}-modules.csv"), "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["platform", "adapter_id", "kind", "first_add", "last_delete", "present_at_head",
                    "n_renames", "names", "n_entries"])
        for aid in sorted(per):
            es = per[aid]
            adds = [e for e in es if e["event"] == "add"]
            dels = [e for e in es if e["event"] == "delete"]
            names = []
            for e in es:
                if e["name"] not in names:
                    names.append(e["name"])
            w.writerow([C["platform"], aid, aid.split("/")[0], adds[0]["date"],
                        "" if aid in live_ids else (dels[-1]["date"] if dels else ""),
                        int(aid in live_ids), sum(e["event"] == "rename" for e in es), "|".join(names), len(adds)])
    # exits with full commit message, for classification
    with open(os.path.join(outdir, f"{C['platform']}-exits-raw.csv"), "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["adapter_id", "name", "date", "commit", "pr", "subject", "artifact_note", "body"])
        for e in rows:
            if e["event"] == "delete":
                body = git(repo, "log", "-1", "--format=%b", e["commit"]).strip()
                body = re.sub(r"\n\s*\n+", "\n", body)[:2000]
                w.writerow([e["adapter_id"], e["name"], e["date"], e["commit"], e["pr"], e["subject"], e["note"], body])
    # validation against the head tree
    head_keys = set()
    for p in git(repo, "ls-tree", "-r", "--name-only", C["ref"]).splitlines():
        k = C["key"](p)
        if k and C["counts"](k[1]) and k[0] not in C["exclude"]:
            head_keys.add(k[0])
    head_comp = {k for k in head_keys if identity.get(k) in comp_ids}
    live_comp = {k for k in live if identity.get(k) in comp_ids}
    with open(os.path.join(outdir, f"{C['platform']}-validation.txt"), "w") as f:
        print(f"repo head {C['ref']} {head}", file=f)
        print(f"identities {len(comp_ids)}; live at head {len(live_ids)}", file=f)
        c = Counter(e["event"] for e in rows)
        print("events " + ", ".join(f"{k} {v}" for k, v in sorted(c.items())), file=f)
        print(f"replay equals head tree: {live_comp == head_comp} "
              f"(replay only {sorted(live_comp - head_comp)}, head only {sorted(head_comp - live_comp)})", file=f)
        print(f"re-entries {sum(1 for e in rows if e['note'].startswith('re-entry'))}", file=f)
        print(f"non-component module keys dropped ({len(dropped)}): {' '.join(dropped)}", file=f)
        print(f"excluded keys: {' '.join(sorted(C['exclude']))}", file=f)
    print(open(os.path.join(outdir, f"{C['platform']}-validation.txt")).read())


if __name__ == "__main__":
    main()
