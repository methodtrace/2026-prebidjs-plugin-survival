"""Code each Prebid.js re-entry subject: restore, version_or_compliance, new_submission, other.
Rules first, then hand codes for the subjects the rules miss (HAND, by PR number).
Usage: pbjs_reentry_code.py data/ecosystems/pbjs-reentry-evidence.csv"""
import csv, re, sys, collections
RES = re.compile(r"restor|reinstat|\bback\b|\bagain\b|re-?add|reviv|re-?introduc|re-?enabl|bring back", re.I)
VER = re.compile(r"(prebid|pbjs|ver\.?|version)\s*\.?(js)?\s*v?(1|2|3|4|5|6|7|8|9|10)(\.(0|x))?\b|\bv(1|3|5)(\.(0|x))?\b|\b(1|3|5)\.(0|x)\b|compl(y|ian)|advertiserdomain|adomain|upgrad|migrat|\bport|\bfloors?\b|video param", re.I)
NEW = re.compile(r"initial|new (bid ?)?(adapter|bidder|module)|^add(ing|s|ed)? |submit|introduc|^init\b", re.I)
HAND = {"3978": "version_or_compliance", "4649": "version_or_compliance", "4585": "restore",
        "4645": "version_or_compliance"}  # body: "based on Prebid 3.0 changes"
p = sys.argv[1]; rows = list(csv.DictReader(open(p)))
for r in rows:
    s = r["subject"]; pr = r["reentry_pr"]
    r["return_type"] = HAND.get(pr) or ("restore" if RES.search(s) else "version_or_compliance" if VER.search(s)
                                         else "new_submission" if NEW.search(s) else "other")
with open(p, "w", newline="") as f:
    w = csv.DictWriter(f, list(rows[0])); w.writeheader(); w.writerows(rows)
P = [r for r in rows if r["exit_class"] == "project"]
print(collections.Counter(r["return_type"] for r in P), len(P))
for r in P:
    if r["return_type"] == "other": print("  ", r["subject"][:90])
