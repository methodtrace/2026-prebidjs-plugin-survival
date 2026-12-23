"""Odds ratios for return after the three Prebid.js purges, with release held fixed (paper Table 8).

Logistic regression by Newton's method on data/ecosystems/restore-cost/pbjs-return-factors.csv, numpy only.
Continuous factors enter as log2(x + 1), so an odds ratio is per doubling of x + 1. Intervals are HC1. They treat
removals as independent although only three commits made them, so they are too narrow.
"with firm size" adds whether the firm ever held two or more bidder codes, counted over the whole history,
which can reflect what happened after the removal. "targeted activity" replaces the commit count with
whether a commit touching at most three adapters touched the adapter in the year before.
Usage: python3 code/ecosystems/return_model.py   (from the repo root)
"""
import csv
import numpy as np

SRC, OUT = "data/ecosystems/restore-cost/pbjs-return-factors.csv", "data/ecosystems/restore-cost/return-model.csv"
CONT = ("commits_prior_year", "age_days", "removed_lines")


def fit(rows, cols):
    X = np.array([[1, r["release"] == "3.0", r["release"] == "5.0"] +
                  [np.log2(float(r[c]) + 1) if c in CONT else float(r[c] != "1") if c == "firm_codes" else float(r[c]) for c in cols]
                  for r in rows], float)
    y = np.array([int(r["returned"]) for r in rows], float)
    b = np.zeros(X.shape[1])
    for _ in range(50):
        p = 1 / (1 + np.exp(-X @ b))
        H = np.linalg.inv((X * (p * (1 - p))[:, None]).T @ X)
        step = H @ (X.T @ (y - p))
        b += step
        if abs(step).max() < 1e-10:
            break
    e = X * (y - p)[:, None]
    n, k = X.shape
    se = np.sqrt(np.diag(H @ (e.T @ e) @ H) * n / (n - k))
    return b, se, len(y), int(y.sum())


rows = [r for r in csv.DictReader(open(SRC)) if r["release"] in ("1.0", "3.0", "5.0") and r["pbs_live"] != ""
        and all(r[c] != "" for c in CONT)]
out = []
base = list(CONT) + ["pbs_live", "adstxt_listed"]
act = "targeted_commit_prior_year"
for name, cols in (("main", base), ("with firm size", base + ["firm_codes"]), ("targeted activity", [act] + base[1:]), ("both activity measures", [act] + base)):
    b, se, n, ret = fit(rows, cols)
    for i, c in enumerate(["release 3.0", "release 5.0"] + cols, 1):
        out.append({"model": name, "factor": c, "n": n, "returned": ret, "odds_ratio": round(np.exp(b[i]), 2),
                    "lo": round(np.exp(b[i] - 1.96 * se[i]), 2), "hi": round(np.exp(b[i] + 1.96 * se[i]), 2)})
with open(OUT, "w", newline="") as f:
    w = csv.DictWriter(f, fieldnames=list(out[0]), lineterminator="\n")
    w.writeheader()
    w.writerows(out)
for r in out:
    print(*r.values())
