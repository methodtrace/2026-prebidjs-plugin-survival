"""Full commit message for every distinct exit commit in screen-exits.csv.
Usage: exit_messages.py <screen-exits.csv> <out.csv> <name=repo|ref|regex>... (specs as in screen_specs.sh)"""
import csv, subprocess, sys
rows = list(csv.DictReader(open(sys.argv[1])))
repos = {a.split("=", 1)[0]: a.split("=", 1)[1].split("|")[0] for a in sys.argv[3:]}
out = []
for eco in dict.fromkeys(r["ecosystem"] for r in rows):
    hs = list(dict.fromkeys(r.get("source_commit") or r["exit_commit"] for r in rows if r["ecosystem"] == eco))
    for i in range(0, len(hs), 200):
        txt = subprocess.run(["git", "-C", repos[eco], "show", "-s", "--format=%x1e%h%x1f%an%x1f%ae%x1f%cI%x1f%B"] + hs[i:i+200],
                             capture_output=True, text=True, errors="replace").stdout
        for rec in txt.split("\x1e")[1:]:
            h, an, ae, d, body = rec.split("\x1f", 4)
            out.append({"ecosystem": eco, "commit": h, "author": an, "author_email": ae, "date": d[:10], "message": body.strip()[:6000]})
with open(sys.argv[2], "w", newline="") as f:
    w = csv.DictWriter(f, fieldnames=list(out[0])); w.writeheader(); w.writerows(out)
print(len(out))
