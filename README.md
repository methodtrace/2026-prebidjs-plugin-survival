# Counting Deleted Prebid.js Plugins as Gone Misreads Their Survival: reproducibility artifact

Data and scripts for "Counting Deleted Prebid.js Plugins as Gone Misreads Their Survival" by Prashant Chaudhary.

## Identifiers

| Record | Identifier |
|---|---|
| This version (1.0.0) | https://doi.org/10.5281/zenodo.25502450 |
| All versions | https://doi.org/10.5281/zenodo.25502449 |
| Preprint | https://doi.org/10.48550/arXiv.2612.39680 |
| Published version | not yet published |
| Repository and tag | https://github.com/methodtrace/2026-prebidjs-plugin-survival, tag v1.0.0 |

## What is here

Every table is built from the public first-parent git history of the repositories in `data/ecosystems/screen/heads.csv`, which also gives the head commit of each. Removal reasons draw on pull-request pages read on 21 December 2026. The descriptions themselves are not included, because they carry GitHub logins. `screen_classify.py` and `ha_classify.py` read those descriptions, so they cannot be rerun from this folder. They show the ordered rules, and their output is `exit-reasons.csv` and `exits-classified.csv`.

## Rebuild the paper's results

Python 3.12 or later with numpy and matplotlib, from this folder. No network and no git are needed for the run itself.

```
python3 -m pip install -r requirements.txt
python3 run_all.py
```

The run takes about two minutes. It checks the package against `MANIFEST.sha256`, reruns the scripts below, and compares every rebuilt table with the manifest. A correct run ends with "all results match MANIFEST.sha256 byte for byte". The manifest lists every file except itself, `README.md` and `CITATION.cff`, which gain identifiers after the release. The figure PDFs are redrawn but not compared, because their bytes depend on the installed fonts and matplotlib version.

The scripts run in this order.

```
AS_IF_P12=1 python3 code/analysis/tables.py
AS_IF_P12=0 python3 code/analysis/tables.py
python3 code/ecosystems/comparison_stats.py
python3 code/ecosystems/direct_counts.py
python3 code/ecosystems/script_only_counts.py
python3 code/ecosystems/robustness.py
python3 code/ecosystems/return_model.py
python3 code/manuscript/comparison_exhibits.py
python3 code/manuscript/check_paper_numbers.py
```

The first two write `data/analysis/` (Prebid 12.0 removals added as if merged) and `data/analysis/master-only/` (main line only). The third runs the survival models and the bootstrap. `direct_counts.py` counts the status at a fixed age, `script_only_counts.py` gives the shares with less curation, `robustness.py` gives equal follow-up, reason for removal, identity rules and purge share, and `return_model.py` fits the model in Table 10. `comparison_exhibits.py` writes the tables and Figures 1, 3 and 4 to `paper/`. The last recomputes the numbers quoted in the running text and compares them with the paper.

## Where each result comes from

| Paper | Data | Script |
|---|---|---|
| Figure 1, Table 2, Figures 3 and 4, RQ1 and RQ2 | data/ecosystems/comparison/ | comparison_stats.py |
| Prebid.js and Prebid Server histories | data/events/ | code/events/ |
| OpenTelemetry, Telegraf, Home Assistant histories | data/ecosystems/*-events.csv, exits-classified.csv | module_events.py |
| The 11 screened ecosystems, raw screen (Appendix A) | data/ecosystems/screen/ | uniform_screen.py, resolve_merge_exits.py |
| Exit reasons, screened ecosystems | screen/exit-reasons.csv, curated/screen-hand.csv | screen_classify.py |
| Returns in the 11 screened ecosystems, one by one | data/ecosystems/screen/returns.csv, column our_verdict | |
| Script-only and rule-only counts, batch size (Table 3, RQ4) | data/ecosystems/comparison/script-only-counts.csv, batch-size.csv | script_only_counts.py |
| Status at age five, entry cohorts (Table 5, RQ2) | data/ecosystems/comparison/status-at-age.csv, prebid-entry-cohorts.csv | direct_counts.py |
| Return within a year, by reason, by identity rule, purge share (Table 4, RQ1, RQ2) | fixed-followup.csv, return-by-reason.csv, identity-rules.csv, purge-share.csv in data/ecosystems/comparison/ | robustness.py |
| Apache Camel | data/ecosystems/camel/ | camel_events.py, camel_summary.py |
| When each return's work began (RQ3) | data/ecosystems/pbjs-return-work.csv | pbjs_return_work.py |
| Notice before removal (RQ4) | data/ecosystems/notice/ | notice_signal.py, notice_summary.py |
| Size at removal and size of the returning change (RQ3, RQ4) | data/ecosystems/restore-cost/restore-cost.csv | restore_cost.py |
| Who came back inside Prebid.js (Table 10) | data/ecosystems/restore-cost/return-model.csv, pbjs-return-factors.csv | return_model.py, pbjs_return_factors.py |
| Bidders named in archived ads.txt files (RQ4) | data/ecosystems/ads-txt/ | ads_txt_listing.py |
| Prebid.js releases (Table 6) | data/analysis/T7-pbjs-release-removals.csv | tables.py |
| Prebid.js returns (Table 7) | data/ecosystems/pbjs-reentry-evidence.csv | pbjs_reentry_evidence.py, pbjs_reentry_code.py |
| When adapters met an announced rule (Table 8, RQ3) | data/ecosystems/rule-compliance/ | pbjs_rule_compliance.py, needs a clone |
| Owner activity (RQ4) | data/ecosystems/owner-activity/exits-activity.csv | owner_activity.py, owner_activity_summary.py |
| Presence in Prebid Server (Table 9) | data/ecosystems/pbjs-pbs-presence.csv | pbjs_pbs_presence.py, run once by code and once by firm |
| Selection rules and the owner-activity test | data/ecosystems/selection-rules.md | |
| Head commits (Appendix B) | data/ecosystems/screen/heads.csv | pin_heads.py |
| Concentration (Appendix C) | data/analysis/master-only/T6-concentration-by-year.csv, data/firms/ | tables.py |

The Camel table was filled in four steps: `camel_events.py`, `camel_join.py` (adds the labels), then `camel_release.py` and `camel_deprecation.py`, which need a clone. Running `camel_join.py` alone drops the last two sets of columns.

`code/ecosystems/screen_specs.sh` holds the path rule of every ecosystem. The scripts that read git histories need local clones and are included to show how the event tables are built.

## Main columns

- Event tables: `adapter_id` is one identity per module, followed through renames. `event` is add, delete, rename, succession, alias_add or alias_delete. In the Prebid tables `date` is the UTC date of the first-parent commit on the main line. The other ecosystems use the date in the committer's own time zone, so a day can differ. Head commits are given in UTC.
- `screen-exits.csv`: one row per exit of a file key. `exit_commit` is the first-parent commit, `source_commit` the commit that deleted the files, `return_date` the first later return.
- `reason`: why a module left. `restructure`, `reverted` and `renamed` mark artifacts, which are not removals.
- `returns.csv`, `our_verdict`: `prebid_like` (removed for a rule, back in compliant form), `reversal`, `successor`, `real_other`, or `artifact`.

## What is masked and what is missing

Author names, logins and author email domains are removed, commit messages are cut to their subject line, people credited in that text are masked, and every email address is removed with only its domain kept. One bidder's contact domain is a person's surname, so it is masked and its `firm_id` reads `danmarketplace_owner`. Commit hashes are kept, because the histories are public and the hashes are needed to check the tables.

The search for renamed modules has no table here. The paper reports its result, and the number of labels that changed when they were checked.

## License

Copyright 2026 Prashant Chaudhary. The scripts under `code/` are licensed under Apache-2.0 (`LICENSE`). Everything else is licensed under CC BY 4.0 (`LICENSE-DATA`).
