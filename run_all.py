#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Prashant Chaudhary
"""Rebuild every result table and compare the whole package with MANIFEST.sha256.

Usage: python3 run_all.py            (needs numpy and matplotlib, see requirements.txt)
       python3 run_all.py --check    (compare only, run nothing)

The figure PDFs are redrawn but not compared after the run, because their bytes depend on the
installed fonts and matplotlib version. The numbers they draw are in the tables that are compared.
"""
import hashlib
import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.abspath(__file__))
STEPS = [
    ("code/analysis/tables.py", {"AS_IF_P12": "1"}),
    ("code/analysis/tables.py", {"AS_IF_P12": "0"}),
    ("code/ecosystems/comparison_stats.py", {}),
    ("code/ecosystems/direct_counts.py", {}),
    ("code/ecosystems/script_only_counts.py", {}),
    ("code/ecosystems/robustness.py", {}),
    ("code/ecosystems/return_model.py", {}),
    ("code/manuscript/comparison_exhibits.py", {}),
    ("code/manuscript/check_paper_numbers.py", {}),
]


def differences(skip_figures):
    bad = []
    with open(os.path.join(ROOT, "MANIFEST.sha256"), encoding="utf-8") as f:
        for line in f:
            digest, path = line.rstrip("\n").split("  ", 1)
            if skip_figures and path.endswith(".pdf"):
                continue
            full = os.path.join(ROOT, path)
            if not os.path.isfile(full):
                bad.append("missing  " + path)
            elif hashlib.sha256(open(full, "rb").read()).hexdigest() != digest:
                bad.append("differs  " + path)
    return bad


def stop(message, lines=()):
    print("\n".join(lines))
    sys.exit(message)


def main():
    check_only = "--check" in sys.argv[1:]
    bad = differences(skip_figures=not check_only)  # an earlier run may have redrawn the figures
    if bad:
        stop("STOP: the package differs from MANIFEST.sha256 before the run", bad)
    print("package is intact", flush=True)
    if check_only:
        return
    for script, extra in STEPS:
        print("run", " ".join([f"{k}={v}" for k, v in extra.items()] + [script]), flush=True)
        env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1", **extra)
        r = subprocess.run([sys.executable, script], cwd=ROOT, env=env, capture_output=True, text=True)
        if r.returncode:
            stop(f"STOP: {script} failed", [r.stdout[-2000:], r.stderr[-2000:]])
    print(r.stdout.strip())
    bad = differences(skip_figures=True)
    if bad:
        stop("STOP: rebuilt files differ from MANIFEST.sha256", bad)
    print("all results match MANIFEST.sha256 byte for byte")


if __name__ == "__main__":
    main()
