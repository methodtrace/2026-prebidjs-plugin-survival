"""Home Assistant: pull the PR description and labels out of scraped PR pages.

The squash commits on dev carry no PR text, so the removal reasons were read from the PR pages
(github.com/home-assistant/core/pull/<n>, scraped 2026-12-21 as markdown). Input: a JSON-lines file
with url and content per page. Output: data/ecosystems/home-assistant-pr-text.csv with the opening
comment (up to 'Type of change'), its author, and the labels the bot added.

Usage: python3 code/ecosystems/ha_pr_text.py <pages.jsonl> data/ecosystems
"""
import csv, json, os, re, sys

src, outdir = sys.argv[1:3]
rows = []
for line in open(src):
    r = json.loads(line)
    pr = r["url"].rstrip("/").rsplit("/", 1)[1]
    c = r.get("content") or ""
    i = c.find("## Conversation")
    body = c[i:] if i >= 0 else c
    m = re.search(r"\*\*\[([^\]]+)\]\(https://github.com/[^)]+\)\*\*\s+commented", body)
    author = m.group(1) if m else ""
    start = m.end() if m else 0
    end = min([j for j in (body.find("## Type of change", start), body.find("## Checklist", start)) if j > 0] or [start + 4000])
    text = body[start:end]
    text = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", text)          # links to their text
    text = re.sub(r"!\[[^\]]*\]", "", text)
    text = re.sub(r"\s+", " ", text).strip()
    text = re.sub(r"^.*?(Member|Contributor|Collaborator|Owner|edited)\s+", "", text[:200]) + text[200:]
    labels = sorted(set(re.findall(r"\[([^\]]+)\]\(https://github.com/home-assistant/core/issues\?q=[^)]*label", c)))
    rows.append(dict(pr=pr, title=re.sub(r" by .*?· Pull Request.*$", "", r.get("title", "")), author=author,
                     labels="|".join(labels), description=text[:3000]))
rows.sort(key=lambda x: int(x["pr"]))
with open(os.path.join(outdir, "home-assistant-pr-text.csv"), "w", newline="") as f:
    w = csv.DictWriter(f, list(rows[0])); w.writeheader(); w.writerows(rows)
print(len(rows), "PR pages;", sum(1 for x in rows if x["description"]), "with text")
