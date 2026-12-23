#!/usr/bin/env python3
"""Build the Prebid.js bid-adapter event table from git history.

Usage: pbjs_events.py <bare or normal clone of prebid/Prebid.js> <out dir>

Writes, in <out dir>:
  pbjs-events.csv           one row per event (schema shared with pbs-*-events.csv)
  pbjs-adapters.csv         one row per adapter identity
  pbjs-pending-prebid12.csv adapter exits that sit on the unmerged prebid-12.0 branch
  pbjs-validation.txt       replay checks against git ls-tree

Conventions (shared with the Prebid Server table):
  * Events are dated on master, first parent only, by committer date in UTC:
    the day a change landed on the main line, whatever branch it was written on.
  * An adapter is present while at least one source file maps to it.
    Source files: src/adapters/<name>.js (0.x era, minus core files),
    modules/<name>BidAdapter.{js,ts}, modules/<name>BidAdapter/*.{js,ts}.
    Markdown docs and tests do not count.
  * Identity: one adapter_id per adapter, the lowercase bidder code at first
    entry. A file that changes path or extension keeps the identity when its
    file key or bidder code matches; a key change joined by a git -M rename
    (similarity >= 50%) in the same commit is a rename, not an exit plus entry.
  * Aliases come from the aliases arrays in adapter source (and adapters.json in
    the 0.x era), read at every release tag on master's first-parent line, and are
    dated by the first tag that shows the change.
"""
import csv
import os
import re
import subprocess
import sys
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor

MAIN = "master"
NON_BIDDER_SRC = {"adapter", "baseAdapter", "bidderFactory", "prebidServer"}
NON_BIDDER_MOD = {"prebidServer"}  # S2S transport, not a bidder

# Exits whose function passes to another adapter of the same firm: succession, not a plain exit.
# Curated by hand, each with its evidence; extend as further cases are confirmed.
SUCCESSIONS = {  # predecessor adapter_id -> (successor adapter_id, evidence)
    "appnexus": ("msft", "PR #16557 (prebid-12.0): Microsoft deprecated the AppNexus adapter in favour of msft, added on master 2025-10-14 in #13952"),
}

RE_SRC = re.compile(r"^src/adapters/([A-Za-z0-9_]+)\.(js|ts)$")
RE_MOD = re.compile(r"^modules/([A-Za-z0-9_-]+)BidAdapter\.(js|ts)$")
RE_DIR = re.compile(r"^modules/([A-Za-z0-9_-]+)BidAdapter/[^/]+\.(js|ts)$")
RE_PR = re.compile(r"\(#(\d+)\)\s*$|#(\d+)")


def file_key(path):
    for rx, excl in ((RE_SRC, NON_BIDDER_SRC), (RE_MOD, NON_BIDDER_MOD), (RE_DIR, NON_BIDDER_MOD)):
        m = rx.match(path)
        if m:
            k = m.group(1)
            return None if k in excl else k
    return None


def git(repo, *args, env=None):
    e = dict(os.environ, TZ="UTC")
    if env:
        e.update(env)
    return subprocess.run(["git", "-C", repo, *args], check=True, capture_output=True, text=True, env=e).stdout


class Blobs:
    """git cat-file --batch reader."""

    def __init__(self, repo):
        self.p = subprocess.Popen(["git", "-C", repo, "cat-file", "--batch"], stdin=subprocess.PIPE, stdout=subprocess.PIPE)

    def get(self, spec):
        self.p.stdin.write(spec.encode() + b"\n")
        self.p.stdin.flush()
        head = self.p.stdout.readline().decode()
        if head.endswith("missing\n"):
            return None
        size = int(head.split()[2])
        data = self.p.stdout.read(size)
        self.p.stdout.read(1)
        return data.decode("utf-8", "replace")


RE_CONST_CODE = re.compile(r"\b(?:const|let|var)\s+BIDDER_CODE\s*(?::\s*\w+\s*)?=\s*['\"]([A-Za-z0-9_\-]+)['\"]")
RE_CODE_LIT = re.compile(r"\bcode\s*:\s*['\"]([A-Za-z0-9_\-]+)['\"]")
RE_CODE_ID = re.compile(r"\bcode\s*:\s*([A-Za-z_$][\w$]*)")


def bidder_code(text, key):
    if not text:
        return key
    m = RE_CONST_CODE.search(text)
    if m:
        return m.group(1)
    # spec.code given as a literal, or as a constant defined in the file
    ma = re.search(r"\baliases\s*:", text)
    for m in RE_CODE_ID.finditer(text):
        if ma and m.start() > ma.start():
            break
        ident = m.group(1)
        d = re.search(r"\b(?:const|let|var)\s+" + re.escape(ident) + r"\s*(?::\s*\w+\s*)?=\s*['\"]([A-Za-z0-9_\-]+)['\"]", text)
        if d:
            return d.group(1)
    m = RE_CODE_LIT.search(text)
    if m and not (ma and m.start() > ma.start()):
        return m.group(1)
    return key


def _bracket(text, i, open_="[", close="]"):
    """text[i] == open_; return the slice up to the matching close."""
    depth = 0
    for j in range(i, len(text)):
        c = text[j]
        if c == open_:
            depth += 1
        elif c == close:
            depth -= 1
            if depth == 0:
                return text[i : j + 1]
    return text[i:]


SKIP_IDENT = {"Object", "entries", "keys", "map", "filter", "isStr", "val", "code", "gvlid", "return", "true", "false"}
RE_LIT = r"['\"]([A-Za-z0-9_\-]+)['\"]"


def _resolve_path(base, spec, files):
    if not spec.startswith("."):
        return None
    parts = os.path.normpath(os.path.join(os.path.dirname(base), spec))
    for cand in (parts, parts + ".js", parts + ".ts", re.sub(r"\.js$", ".ts", parts)):
        if cand in files:
            return cand
    return None


def _array_codes(arr, text, path, files, depth):
    out = set(re.findall(r"\bcode\s*:\s*" + RE_LIT, arr))
    inner = arr[1:-1] if arr.startswith("[") else arr
    bare = inner
    while True:  # drop nested objects and arrays, keep top-level elements
        b2 = re.sub(r"\{[^{}]*\}", "", bare)
        b2 = re.sub(r"\[[^\[\]]*\]", "", b2)
        if b2 == bare:
            break
        bare = b2
    out |= set(re.findall(RE_LIT, bare))
    for ident in re.findall(r"\.\.\.\s*([A-Za-z_$][\w$]*)", inner):
        out |= _ident_codes(ident, text, path, files, depth + 1)
    for ident in re.findall(r"(?:^|,)\s*([A-Za-z_$][\w$]*)\s*(?=,|$)", bare.strip()):
        c = _arg_code(ident, text)  # an element that is a string constant
        if c:
            out.add(c)
    return out


def _ident_codes(ident, text, path, files, depth, allow_obj=False):
    """Alias codes held by a constant: an array, or (allow_obj, for Object.keys/entries) an object's keys."""
    if depth > 4 or ident in SKIP_IDENT:
        return set()
    d = re.search(r"\b(?:const|let|var)\s+" + re.escape(ident) + r"\s*(?::[^=\n]+)?=\s*([\[{])", text)
    if d:
        i = d.end() - 1
        if text[i] == "[":
            return _array_codes(_bracket(text, i), text, path, files, depth)
        if not allow_obj:
            return set()
        obj = _bracket(text, i, "{", "}")[1:-1]
        flat = obj
        while True:
            f2 = re.sub(r"\{[^{}]*\}", "", flat)
            if f2 == flat:
                break
            flat = f2
        return set(re.findall(r"(?:^|[,{\s])['\"]?([A-Za-z0-9_\-]+)['\"]?\s*:", flat))
    m = re.search(r"import\s*\{[^}]*\b" + re.escape(ident) + r"\b[^}]*\}\s*from\s*['\"]([^'\"]+)['\"]", text)
    if m and files is not None:
        tgt = _resolve_path(path, m.group(1), files)
        if tgt:
            return _ident_codes(ident, files[tgt](), tgt, files, depth + 1, allow_obj)
    return set()


def parse_aliases(text, path="", files=None):
    """Alias bidder codes declared in an adapter's spec (aliases: [...] or a constant, local or imported)."""
    if not text:
        return set()
    out = set()
    for m in re.finditer(r"\baliases\s*:\s*", text):
        j = m.end()
        if j < len(text) and text[j] == "[":
            out |= _array_codes(_bracket(text, j), text, path, files, 0)
            continue
        expr = re.match(r"[^,\n}]*", text[j:]).group(0).strip()
        m_obj = re.match(r"Object\.(?:entries|keys)\(\s*([A-Za-z_$][\w$]*)", expr)
        m_mem = re.match(r"([A-Za-z_$][\w$]*)\.([A-Za-z_$][\w$]*)\s*$", expr)
        m_id = re.match(r"([A-Za-z_$][\w$]*)", expr)
        if m_obj:  # an object keyed by alias code
            out |= _ident_codes(m_obj.group(1), text, path, files, 0, allow_obj=True)
        elif m_mem:  # Holder.prop: the array held by prop (a property or a getter) of Holder
            d = re.search(r"\b(?:get\s+" + re.escape(m_mem.group(2)) + r"\s*\(\)\s*\{\s*return\s*|"
                          + re.escape(m_mem.group(2)) + r"\s*:\s*)\[", text)
            if d:
                out |= _array_codes(_bracket(text, d.end() - 1), text, path, files, 0)
        elif m_id:  # a constant, possibly followed by .map(...)
            out |= _ident_codes(m_id.group(1), text, path, files, 0)
    return out


def _arg_code(arg, text):
    arg = arg.strip()
    m = re.fullmatch(RE_LIT, arg)
    if m:
        return m.group(1)
    m = re.fullmatch(r"[A-Za-z_$][\w$]*\.([A-Za-z_$][\w$]*)", arg)
    if m:
        d = re.search(r"\b" + re.escape(m.group(1)) + r"\s*:\s*" + RE_LIT, text)
        return d.group(1) if d else None
    m = re.fullmatch(r"[A-Za-z_$][\w$]*", arg)
    if m:
        d = re.search(r"\b(?:const|let|var)\s+" + re.escape(arg) + r"\s*=\s*" + RE_LIT, text)
        return d.group(1) if d else None
    return None


def parse_alias_calls(text):
    """0.x/1.x style: adaptermanager.aliasBidAdapter(host, alias) -> {(alias, host_code)}."""
    pairs = set()
    for m in re.finditer(r"aliasBidAdapter\(\s*([^,()]+),\s*([^,()]+)\)", text or ""):
        h, a = _arg_code(m.group(1), text), _arg_code(m.group(2), text)
        if h and a:
            pairs.add((a, h))
    return pairs


def parse_adapters_json(text):
    """0.x adapters.json: entries like {"appnexus": {"alias": "brealtime"}}."""
    import json

    pairs = set()
    try:
        data = json.loads(text)
    except Exception:
        return pairs
    for e in data:
        if isinstance(e, dict):
            for host, v in e.items():
                if isinstance(v, dict):
                    al = v.get("alias")
                    for a in al if isinstance(al, list) else [al]:
                        if a:
                            pairs.add((a, host))
    return pairs


def pr_of(subject):
    m = re.search(r"\(#(\d+)\)\s*$", subject) or re.search(r"#(\d+)", subject)
    return m.group(1) if m else ""


# ---------------------------------------------------------------- file history

def read_history(repo):
    out = git(
        repo, "log", "--first-parent", "-m", "--reverse", "-M50%", "--name-status",
        "--date=format-local:%Y-%m-%d", "--format=@@%H\x1f%cd\x1f%s", MAIN, "--", "src/adapters", "modules",
    )
    commits = []
    cur = None
    for line in out.splitlines():
        if line.startswith("@@"):
            h, d, s = line[2:].split("\x1f", 2)
            cur = {"sha": h, "date": d, "subject": s, "changes": []}
            commits.append(cur)
        elif line.strip() and cur is not None:
            parts = line.split("\t")
            st = parts[0]
            if st.startswith("R") or st.startswith("C"):
                cur["changes"].append((st[0], parts[1], parts[2], int(st[1:] or 100)))
            else:
                cur["changes"].append((st[0], None, parts[1], 100))
    return commits


def build_events(repo):
    blobs = Blobs(repo)
    commits = read_history(repo)
    present_files = {}  # path -> key
    key_id = {}  # file key -> adapter_id
    id_name = {}  # adapter_id -> current bidder code
    id_path = {}  # adapter_id -> a current source path
    ever_ids = set()
    last_delete = {}  # adapter_id -> date
    events = []
    code_mismatch = []

    def ids_present():
        s = defaultdict(set)
        for p, k in present_files.items():
            s[key_id[k]].add(p)
        return s

    before = {}
    for c in commits:
        sha, date = c["sha"], c["date"]
        before = ids_present()
        renames_from = {}  # new key -> (old key, similarity)
        new_keys = []
        for st, old, new, sim in c["changes"]:
            if st == "D":
                present_files.pop(new, None)
            elif st == "R":
                ok = present_files.pop(old, None)
                nk = file_key(new)
                if nk:
                    present_files[new] = nk
                    if ok and ok != nk:
                        renames_from[nk] = (ok, sim)
                    if nk not in key_id:
                        new_keys.append((nk, new))
            elif st in ("A", "M", "C", "T"):
                nk = file_key(new)
                if nk:
                    present_files[new] = nk
                    if nk not in key_id:
                        new_keys.append((nk, new))
        # assign identities to keys seen for the first time
        gone_ids_now = None
        for nk, path in new_keys:
            if nk in key_id:
                continue
            code = bidder_code(blobs.get(f"{sha}:{path}"), nk)
            if code.lower() != nk.lower() and (date, sha[:9], path, nk, code) not in code_mismatch:
                code_mismatch.append((date, sha[:9], path, nk, code))
            method = "presence"
            if nk in renames_from and renames_from[nk][0] in key_id:
                aid = key_id[renames_from[nk][0]]
                method = "git-M"
            elif code.lower() in ever_ids:
                aid = code.lower()
            elif nk.lower() in ever_ids:
                aid = nk.lower()
            else:
                aid = code.lower()
            key_id[nk] = aid
            c.setdefault("assign", {})[aid] = (nk, code, method, path)
        after = ids_present()
        pr = pr_of(c["subject"])
        assign = c.get("assign", {})
        for aid in sorted(set(after) - set(before)):
            nk, code, method, path = assign.get(aid, (None, None, "presence", None))
            path = path or sorted(after[aid])[0]
            if code is None:
                code = bidder_code(blobs.get(f"{sha}:{path}"), file_key(path))
            note = ""
            if aid in ever_ids:
                note = f"re-entry; last exit {last_delete.get(aid, '')}"
            events.append(dict(platform="pbjs", adapter_id=aid, name=code, event="add", date=date, commit=sha, pr=pr,
                               path=path, prev_name="", alias_of="", method="presence", note=note))
            ever_ids.add(aid)
            id_name[aid] = code
        for aid in sorted(set(before) - set(after)):
            path = sorted(before[aid])[0]
            events.append(dict(platform="pbjs", adapter_id=aid, name=id_name.get(aid, aid), event="delete", date=date,
                               commit=sha, pr=pr, path=path, prev_name="", alias_of="", method="presence", note=""))
            last_delete[aid] = date
        for aid in sorted(set(before) & set(after)):
            if aid in assign:
                nk, code, method, path = assign[aid]
                if code != id_name.get(aid):
                    events.append(dict(platform="pbjs", adapter_id=aid, name=code, event="rename", date=date, commit=sha,
                                       pr=pr, path=path, prev_name=id_name.get(aid, ""), alias_of="", method=method,
                                       note=f"file {renames_from.get(nk, ('', 0))[0] or '?'} -> {nk}"))
                    id_name[aid] = code
        for aid, paths in after.items():
            id_path[aid] = sorted(paths)[0]
    head_sha = git(repo, "rev-parse", MAIN).strip()
    return events, present_files, key_id, id_name, code_mismatch, commits, head_sha


# ---------------------------------------------------------------- aliases

def release_tags(repo):
    """Release tags whose commit is on master's first-parent line, oldest first."""
    fp = set(git(repo, "rev-list", "--first-parent", MAIN).split())
    rows = []
    for line in git(repo, "for-each-ref", "--format=%(refname:short)\x1f%(objectname)\x1f%(*objectname)", "refs/tags").splitlines():
        name, obj, peeled = line.split("\x1f")
        sha = peeled or obj
        if sha in fp and re.match(r"^v?\d+\.\d+\.\d+$", name):
            rows.append((name, sha))
    dates = {}
    for name, sha in rows:
        dates[sha] = git(repo, "show", "-s", "--date=format-local:%Y-%m-%d", "--format=%cd", sha).strip()
    return sorted(((dates[s], n, s) for n, s in rows), key=lambda r: (r[0], [int(x) for x in r[1].lstrip("v").split(".")]))


def _tag_aliases(args):
    repo, sha = args
    blobs = Blobs(repo)
    listing = git(repo, "ls-tree", "-r", sha, "--", "src", "modules", "libraries", "adapters.json")
    blob_of = {}
    for line in listing.splitlines():
        meta, path = line.split("\t", 1)
        blob_of[path] = meta.split()[2]
    cache = {}

    def reader(p):
        return lambda: cache.setdefault(p, blobs.get(blob_of[p]) or "")

    files = {p: reader(p) for p in blob_of if p.endswith((".js", ".ts"))}
    pairs = set()
    unresolved = []
    if "adapters.json" in blob_of:
        pairs |= {(a, "@" + h) for a, h in parse_adapters_json(blobs.get(blob_of["adapters.json"]) or "[]")}
    for path in blob_of:
        k = file_key(path)
        if not k:
            continue
        text = files[path]()
        found = parse_aliases(text, path, files)
        if re.search(r"\baliases\s*:", text) and not found and not re.search(r"\baliases\s*:\s*\[\s*\]", text):
            unresolved.append(path)
        for a in found:
            pairs.add((a, k))
        pairs |= {(a, "@" + h) for a, h in parse_alias_calls(text)}
    return sha, (pairs, unresolved)


def alias_events(repo, key_id, id_name):
    tags = release_tags(repo)
    head = git(repo, "rev-parse", MAIN).strip()
    hdate = git(repo, "show", "-s", "--date=format-local:%Y-%m-%d", "--format=%cd", head).strip()
    tags.append((hdate, "master", head))
    workers = os.cpu_count() or 1
    with ProcessPoolExecutor(max_workers=workers) as ex:
        res = dict(ex.map(_tag_aliases, [(repo, s) for _, _, s in tags], chunksize=4))
    unresolved_head = res[head][1]
    res = {k: v[0] for k, v in res.items()}
    code_to_id = {v.lower(): k for k, v in id_name.items()}

    def host_id(h):
        if h.startswith("@"):  # adapters.json names the host by bidder code
            h = h[1:]
            return code_to_id.get(h.lower(), key_id.get(h, h.lower()))
        return key_id.get(h, h.lower())

    events = []
    prev = set()
    for date, name, sha in tags:
        cur = {(a, host_id(h)) for a, h in res[sha]}
        cur = {(a, h) for a, h in cur if a.lower() != h}
        for a, h in sorted(cur - prev):
            events.append(dict(platform="pbjs", adapter_id=h, name=a, event="alias_add", date=date, commit=sha, pr="",
                               path="", prev_name="", alias_of=h, method="config", note=f"first seen at tag {name}"))
        for a, h in sorted(prev - cur):
            events.append(dict(platform="pbjs", adapter_id=h, name=a, event="alias_delete", date=date, commit=sha, pr="",
                               path="", prev_name="", alias_of=h, method="config", note=f"gone at tag {name}"))
        prev = cur
    return events, tags, prev, unresolved_head


# ---------------------------------------------------------------- Prebid 12 branch

def pending_prebid12(repo, key_id, id_name, branch="origin/prebid-12.0"):
    refs = git(repo, "for-each-ref", "--format=%(refname)", "refs/heads", "refs/remotes").split()
    cand = [r for r in refs if r.endswith("/prebid-12.0") or r == "refs/heads/prebid-12.0"]
    if not cand:
        return [], None
    ref = cand[0]
    base = git(repo, "merge-base", MAIN, ref).strip()
    tip = git(repo, "rev-parse", ref).strip()
    ahead = int(git(repo, "rev-list", "--count", f"{MAIN}..{ref}").strip())
    behind = int(git(repo, "rev-list", "--count", f"{ref}..{MAIN}").strip())
    # compare the branch tip with the merge base, so adapters added on master after the fork are not counted
    head_files = {p for p in git(repo, "ls-tree", "-r", "--name-only", base, "--", "src/adapters", "modules").splitlines() if file_key(p)}
    main_files = {p for p in git(repo, "ls-tree", "-r", "--name-only", MAIN, "--", "src/adapters", "modules").splitlines() if file_key(p)}
    main_ids = {key_id.get(file_key(p), file_key(p).lower()) for p in main_files}
    br_files = {p for p in git(repo, "ls-tree", "-r", "--name-only", ref, "--", "src/adapters", "modules").splitlines() if file_key(p)}
    head_ids = {key_id.get(file_key(p), file_key(p).lower()) for p in head_files}
    br_ids = {key_id.get(file_key(p), file_key(p).lower()) for p in br_files}
    # which branch commit removed each file
    log = git(repo, "log", "--reverse", "--name-status", "--diff-filter=D", "--date=format-local:%Y-%m-%d",
              "--format=@@%H\x1f%cd\x1f%s", f"{MAIN}..{ref}", "--", "src/adapters", "modules")
    who = {}
    cur = None
    for line in log.splitlines():
        if line.startswith("@@"):
            cur = line[2:].split("\x1f", 2)
        elif line.startswith("D\t") and cur:
            k = file_key(line[2:])
            if k:
                who[key_id.get(k, k.lower())] = (cur, line[2:])
    rows = []
    for aid in sorted((head_ids - br_ids) & main_ids):
        (sha, date, subj), path = who.get(aid, (("", "", ""), ""))
        rows.append(dict(platform="pbjs", adapter_id=aid, name=id_name.get(aid, aid), event="delete", date=date,
                         commit=sha, pr=pr_of(subj), path=path, prev_name="", alias_of="", method="branch",
                         note=f"on {ref.split('/', 2)[-1]} only, not on {MAIN}"
                         + (f"; succession: succeeded by {SUCCESSIONS[aid][0]} ({SUCCESSIONS[aid][1]})" if aid in SUCCESSIONS else "")))
    added = sorted(br_ids - head_ids)
    return rows, dict(ref=ref, base=base, tip=tip, ahead=ahead, behind=behind, added=added)


# ---------------------------------------------------------------- validation

def present_ids_at(repo, sha, key_id):
    files = [p for p in git(repo, "ls-tree", "-r", "--name-only", sha, "--", "src/adapters", "modules").splitlines() if file_key(p)]
    return {key_id.get(file_key(p), "?" + file_key(p)) for p in files}


def succession_events(events, head_ids):
    """event=succession on the successor, dated at the successor's first add (shared PBS convention)."""
    rows = []
    for pred, (succ, why) in SUCCESSIONS.items():
        add = next((e for e in events if e["adapter_id"] == succ and e["event"] == "add"), None)
        if not add:
            continue
        status = "predecessor still on master" if pred in head_ids else "predecessor exited on master"
        rows.append(dict(platform="pbjs", adapter_id=succ, name=add["name"], event="succession", date=add["date"],
                         commit=add["commit"], pr=add["pr"], path=add["path"], prev_name=pred, alias_of="",
                         method="curated", note=f"{status}; {why}"))
    return rows


def mark_absorbed(repo, events, key_id, id_name):
    """An exit whose bidder code is an alias of another present adapter in the same commit is absorbed."""
    del_commits = sorted({e["commit"] for e in events if e["event"] == "delete"})
    with ProcessPoolExecutor(max_workers=os.cpu_count() or 1) as ex:
        res = dict(ex.map(_tag_aliases, [(repo, c) for c in del_commits]))
    n = 0
    for e in events:
        if e["event"] != "delete":
            continue
        pairs = res[e["commit"]][0]
        hosts = sorted({h for a, h in pairs if a.lower() in (e["name"].lower(), e["adapter_id"])})
        if hosts:
            h = hosts[0]
            code_to_id = {v.lower(): k for k, v in id_name.items()}
            hid = code_to_id.get(h[1:].lower(), h[1:].lower()) if h.startswith("@") else key_id.get(h, h.lower())
            e["alias_of"] = hid
            e["note"] = (f"absorbed: continues as an alias of {hid}" + ("; " + e["note"] if e["note"] else ""))
            e["method"] = "presence+config"
            n += 1
    return n


RE_MAINT = re.compile(r"Maintainer\W*:?\W*[^\s@]+@([A-Za-z0-9.\-]+[A-Za-z0-9])", re.I)


def maintainer_domains(repo, events, head_ids, key_id):
    """Email domain of the Maintainer line in the adapter's .md, at head or just before its last exit."""
    blobs = Blobs(repo)
    last = {}
    for e in events:
        if e["event"] in ("add", "delete", "rename"):
            last[e["adapter_id"]] = e
    out = {}
    for aid, e in last.items():
        commit = MAIN if aid in head_ids else e["commit"] + "^1"
        keys = [k for k, v in key_id.items() if v == aid]
        dom = ""
        for k in keys:
            for md in (f"modules/{k}BidAdapter.md", f"modules/{k}BidAdapter/index.md"):
                m = RE_MAINT.search(blobs.get(f"{commit}:{md}") or "")
                if m:
                    dom = m.group(1).lower()
                    break
            if dom:
                break
        out[aid] = dom
    return out


def main():
    repo, outdir = sys.argv[1], sys.argv[2]
    os.makedirs(outdir, exist_ok=True)
    events, present_files, key_id, id_name, mism, commits, head_sha = build_events(repo)
    aev, tags, head_aliases, unres = alias_events(repo, key_id, id_name)
    pend, pinfo = pending_prebid12(repo, key_id, id_name)
    head_ids0 = {key_id[k] for k in present_files.values()}
    n_absorbed = mark_absorbed(repo, events, key_id, id_name)
    sev = succession_events(events, head_ids0)
    mdom = maintainer_domains(repo, events, head_ids0, key_id)

    cols = ["platform", "adapter_id", "name", "event", "date", "commit", "pr", "path", "prev_name", "alias_of", "method", "note"]
    order = {"add": 0, "rename": 1, "succession": 2, "alias_add": 3, "alias_delete": 4, "delete": 5}
    allev = sorted(events + aev + sev, key=lambda e: (e["date"], order[e["event"]], e["adapter_id"], e["name"]))
    with open(os.path.join(outdir, "pbjs-events.csv"), "w", newline="") as f:
        w = csv.DictWriter(f, cols)
        w.writeheader()
        w.writerows(allev)
    with open(os.path.join(outdir, "pbjs-pending-prebid12.csv"), "w", newline="") as f:
        w = csv.DictWriter(f, cols)
        w.writeheader()
        w.writerows(pend)

    # per-adapter summary
    head_ids = {key_id[k] for k in present_files.values()}
    summ = {}
    for e in events:
        s = summ.setdefault(e["adapter_id"], dict(platform="pbjs", adapter_id=e["adapter_id"], first_add="", last_delete="",
                                                  present_at_head="", n_renames=0, n_aliases=0, names=[] ,n_entries=0))
        if e["event"] == "add":
            s["n_entries"] += 1
            s["first_add"] = s["first_add"] or e["date"]
        elif e["event"] == "delete":
            s["last_delete"] = e["date"]
        elif e["event"] == "rename":
            s["n_renames"] += 1
        if e["name"] not in s["names"]:
            s["names"].append(e["name"])
    alias_ever = defaultdict(set)
    for e in aev:
        if e["event"] == "alias_add":
            alias_ever[e["alias_of"]].add(e["name"])
    for aid, s in summ.items():
        s["present_at_head"] = "1" if aid in head_ids else "0"
        if aid in head_ids:
            s["last_delete"] = ""
        s["n_aliases"] = len(alias_ever.get(aid, ()))
        s["names"] = ";".join(s["names"])
        s["maintainer_domain"] = mdom.get(aid, "")
    scols = ["platform", "adapter_id", "first_add", "last_delete", "present_at_head", "n_renames", "n_aliases", "names", "n_entries", "maintainer_domain"]
    with open(os.path.join(outdir, "pbjs-adapters.csv"), "w", newline="") as f:
        w = csv.DictWriter(f, scols)
        w.writeheader()
        w.writerows(sorted(summ.values(), key=lambda s: (s["first_add"], s["adapter_id"])))

    # validation: replay events per first-parent commit against ls-tree
    lines = []
    head_true = present_ids_at(repo, head_sha, key_id)
    lines.append(f"head {head_sha} {commits[-1]['date']}: replay {len(head_ids)} ids, ls-tree {len(head_true)} ids, "
                 f"diff replay-only={sorted(head_ids - head_true)} ls-only={sorted(head_true - head_ids)}")
    by_commit = defaultdict(list)
    for e in events:
        by_commit[e["commit"]].append(e)
    fp = git(repo, "rev-list", "--first-parent", "--reverse", MAIN).split()
    checks = {s for _, _, s in tags[:: max(1, len(tags) // 40)]} | {tags[-1][2]}
    live = set()
    bad = 0
    nchk = 0
    for sha in fp:
        for e in by_commit.get(sha, ()):
            if e["event"] == "add":
                live.add(e["adapter_id"])
            elif e["event"] == "delete":
                live.discard(e["adapter_id"])
        if sha in checks:
            truth = present_ids_at(repo, sha, key_id)
            nchk += 1
            if truth != live:
                bad += 1
                lines.append(f"MISMATCH at {sha[:9]}: replay-only={sorted(live - truth)[:10]} ls-only={sorted(truth - live)[:10]}")
    lines.append(f"absorbed exits (bidder code continues as an alias in the same commit): {n_absorbed}; succession rows: {len(sev)}")
    lines.append(f"maintainer_domain filled: {sum(1 for v in mdom.values() if v)} of {len(mdom)}")
    lines.append(f"tag checkpoints checked: {nchk}, mismatches: {bad}")
    lines.append(f"release tags on first-parent line used for aliases: {len(tags) - 1} (+ master head)")
    lines.append(f"aliases at master head: {len(head_aliases)} (alias, host) pairs; adapter files with an aliases field the parser could not resolve: {len(unres)} {unres}")
    lines.append(f"bidder code differs from file key at first entry: {len(mism)} files (listed below)")
    for m in mism:
        lines.append("  code-mismatch " + " ".join(m))
    if pinfo:
        lines.append(f"prebid-12.0: tip {pinfo['tip'][:9]}, merge-base {pinfo['base'][:9]}, {pinfo['ahead']} commits ahead of and {pinfo['behind']} behind {MAIN}, "
                     f"{len(pend)} adapters present at the merge base and on {MAIN} but absent on the branch, adapters new on branch: {pinfo['added']}")
    with open(os.path.join(outdir, "pbjs-validation.txt"), "w") as f:
        f.write("\n".join(lines) + "\n")
    print("\n".join(lines[:6]))
    print(f"events: {len(events)} file-history, {len(aev)} alias; adapters: {len(summ)}; present at head: {len(head_ids)}")


if __name__ == "__main__":
    main()
