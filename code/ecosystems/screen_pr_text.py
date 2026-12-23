"""PR descriptions for exit commits of the screened ecosystems (scraped PR pages, JSON lines).
Usage: screen_pr_text.py <pages.jsonl> <out.csv>"""
import csv, json, re, sys
ECO = {"airbytehq/airbyte": "airbyte", "run-llama/llama_index": "llamaindex", "langchain-ai/langchain": "langchain",
       "n8n-io/n8n": "n8n", "apache/superset": "superset", "nextauthjs/next-auth": "authjs",
       "rudderlabs/rudder-transformer": "rudderstack", "activemerchant/active_merchant": "activemerchant",
       "segmentio/analytics.js-integrations": "segment"}
CUT = re.compile(r"\(https://github.com/apps/[^)]*\)|requested review from|## Review / Merge checklist|\*\*Checklist\*\*|## Checklists?\b|### Developer checklist|#+ Suggested Checklist|## Type of change|## How (Has This Been )?Tested|approved these changes|View reviewed changes|requested a review|Bot\*\* commented|\bBot commented|### \*\*|added \d+ commits?|\bOutdated\b|Suggestions cannot be applied|Loading status checks|# Verified This commit|# Unverified|` [0-9a-f]{7} `|This was referenced|mentioned this pull request", re.I)
TEMPLATE = re.compile(r"## Pre-merge Checklist.*$|Expand the relevant checklist.*$|## Recommended reading order.*$|_Describe (what the change is solving|the solution)_|_It helps to add screenshots[^_]*_|## (What|How|Review guide|User Impact|Can this PR be safely reverted[^#]*)\b|Please include a summary of the change and which issue is fixed\.[^#]*", re.I)
rows = []
for line in open(sys.argv[1]):
    r = json.loads(line)
    m = re.match(r"https://github.com/([^/]+/[^/]+)/pull/(\d+)", r["url"])
    c = r.get("content") or ""
    i = c.find("## Conversation"); body = c[i:] if i >= 0 else c
    a = re.search(r"\*\*\[([^\]]+)\]\(https://github.com/[^)]+\)\*\*\s+commented", body)
    start = a.end() if a else 0
    text = body[start:start + 3000]
    text = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", text); text = re.sub(r"!\[[^\]]*\]", "", text)
    text = re.sub(r"\s+", " ", text).strip()
    # Keep only the opening description: cut at the first review, bot or UI element, then drop template prompts.
    cut = [m.start() for m in CUT.finditer(text)]
    if cut: text = text[:min(cut)]
    text = TEMPLATE.sub(" ", text).strip()
    rows.append(dict(ecosystem=ECO[m.group(1)], pr=m.group(2), author=a.group(1) if a else "",
                     title=re.sub(r" by .*?· Pull Request.*$", "", r.get("title", "")), description=text[:2500]))
with open(sys.argv[2], "w", newline="") as f:
    w = csv.DictWriter(f, list(rows[0])); w.writeheader(); w.writerows(rows)
print(len(rows), sum(1 for x in rows if len(x["description"]) > 40), "with text")
