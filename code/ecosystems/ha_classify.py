"""Home Assistant: first-pass exit reasons from PR text, by ordered rules.

Writes data/ecosystems/curated/home-assistant-exit-reasons.csv in the shared curated format, with
method=rule and the matched phrase as evidence. Hand corrections go in HAND (domain, exit date) and
win over the rules. Audit of the rules: data/ecosystems/README.md.

Usage: python3 code/ecosystems/ha_classify.py data/ecosystems
"""
import csv, os, re, sys

out = sys.argv[1]
RULES = [  # (reason, pattern) in priority order; first match wins
    ("reverted", r"\brevert"),
    ("restructure", r"\bmerg(e|ed|ing)\b[^.]{0,60}\binto\b|consolidat|ghost folder|\bsplit\b|moved? (it )?(in)?to the|convert(ed)? [^.]{0,40} into|is now part of|has been integrated into|combined into|folded into"),
    ("firm_request", r"(at the|on) request of|requested (by|that) (the )?(manufacturer|company|vendor|owner)|asked (us )?to remove|cease and desist|legal (reasons|request)|by request of"),
    ("rule_noncompliant", r"adr[- ]?0*\d+|architecture decision|web ?scrap|scraping|scrapes|parsing (of )?(the )?(web|html)|not allowed|violat|does not (comply|meet)|config(uration)? flow (is )?required"),
    ("defunct", r"shut ?(down|off)|shutdown|discontinu|no longer (work|available|exist|function|operat|support|provid|maintained by|accessible|offered)|defunct|ceased|cease to|end[- ]of[- ]life|\beol\b|sunset|retired|went offline|is offline|dead|broken|stopped working|not working|doesn'?t work|does not work|api (has been|was|is) (removed|closed|shut|deprecated|discontinued)|service (is )?(gone|closed|terminated)|closed (its|the) api|out of business|bankrupt"),
    ("superseded", r"replaced by|in favou?r of|superseded|instead use|use the [a-z0-9 _\-]+ integration instead|obsolete|has a (new|native)|now (has|supports) (a |an )?(native|new|official)|successor"),
    ("unmaintained", r"librar(y|ies)|dependenc|unmaintained|not maintained|no (active )?(code ?owner|maintainer)|abandon|python 3\.\d+|incompatib|archived|nobody|no one|low usage|analytics|few (users|installations)|no users|0 installations"),
    ("deprecated_unstated", r"deprecat"),
]
HAND = {  # hand reading of PR text where the rules found nothing (2026-12-21)
    ("httpinterface", "2015-03-03"): ("restructure", "replaced by http in the 2015 rewrite"),
    ("scheduler", "2015-09-15"): ("unstated", "no PR"),
    ("garage_door", "2016-10-25"): ("superseded", "entity domain replaced by cover"),
    ("hvac", "2016-10-25"): ("superseded", "entity domain replaced by climate"),
    ("motor", "2016-10-25"): ("superseded", "entity domain replaced by cover"),
    ("thermostat", "2016-10-25"): ("superseded", "entity domain replaced by climate"),
    ("insteon_local", "2019-04-04"): ("alias_removed", "placeholder that forwarded users to insteon"),
    ("insteon_plm#2", "2019-04-04"): ("alias_removed", "placeholder that forwarded users to insteon"),
    ("introduction", "2019-04-09"): ("superseded", "frontend shows the card; should not be an integration"),
    ("uber", "2019-06-11"): ("defunct", "Uber API going away June 13, 2019"),
    ("owlet", "2020-01-25"): ("defunct", "API deprecated by the vendor, no replacement"),
    ("fritzdect", "2020-01-31"): ("superseded", "duplicate of fritzbox"),
    ("weblink", "2020-02-20"): ("superseded", "old states UI; Lovelace cards replace it"),
    ("history_graph", "2020-02-20"): ("superseded", "old states UI; Lovelace card replaces it"),
    ("pushetta", "2020-04-21"): ("defunct", "service offline since September 2019"),
    ("yessssms", "2020-11-15"): ("unstated", "no reason in PR text"),
    ("synology", "2021-02-13"): ("superseded", "synology_dsm replaces it"),
    ("xfinity", "2021-02-13"): ("unstated", "deprecated earlier; reason not in removal PR"),
    ("tesla", "2021-09-08"): ("defunct", "Tesla login security blocks third-party logins"),
    ("wink", "2021-10-14"): ("unstated", "deprecated earlier; reason not in removal PR"),
    ("lyft", "2021-10-14"): ("defunct", "impossible to obtain the needed API keys"),
    ("dyson", "2021-11-09"): ("unstated", "reason only in linked issues #46400, #53801"),
    ("iota", "2021-11-09"): ("defunct", "old IOTA network no longer maintained after Chrysalis"),
    ("mychevy", "2021-11-14"): ("defunct", "not working for 6 months after GM auth changes"),
    ("ee_brightbox", "2022-01-10"): ("unstated", "follow-up to #51069/#52304"),
    ("apns", "2022-02-24"): ("unstated", "deprecated earlier; reason not in removal PR"),
    ("zwave_mqtt", "2022-03-14"): ("superseded", "OpenZWave replaced by Z-Wave JS"),
    ("zwave", "2022-03-18"): ("superseded", "old Z-Wave replaced by Z-Wave JS"),
    ("ialarm_xr", "2022-06-06"): ("firm_request", "removed under explicit Antifurto365 request"),
    ("ambee", "2022-09-14"): ("unstated", "deprecated earlier; reason not in removal PR"),
    ("uscis", "2022-09-14"): ("unstated", "deprecated earlier; reason not in removal PR"),
    ("flunearyou", "2022-09-21"): ("defunct", "no longer functioning"),
    ("climacell", "2022-09-23"): ("firm_rebrand", "ClimaCell became Tomorrow.io; users move to tomorrowio"),
    ("magicseaweed", "2023-03-25"): ("defunct", "not functioning"),
    ("discovery", "2023-07-19"): ("superseded", "legacy discovery logic"),
    ("imap_email_content", "2023-09-05"): ("reverted", "removed and restored the next day; final removal 2023-10-02"),
    ("imap_email_content", "2023-10-02"): ("superseded", "users migrated to imap"),
    ("facebox", "2024-01-14"): ("defunct", "users can no longer get API keys; 1 installation"),
    ("ambiclimate", "2024-05-06"): ("defunct", "Ambiclimate services terminated March 31, 2024"),
    ("asterisk_cdr", "2024-08-05"): ("unstated", "deprecated in 2024.3; reason not in removal PR"),
    ("asterisk_mbox", "2024-08-05"): ("unstated", "deprecated in 2024.3; reason not in removal PR"),
    ("logi_circle", "2024-08-12"): ("defunct", "Logitech stopped accepting API applications"),
    ("mailbox", "2024-08-28"): ("superseded", "platform no longer used by any core integration"),
    ("lgthinq", "2024-09-18"): ("restructure", "development continues as lg_thinq"),
    ("google_domains", "2024-10-02"): ("defunct", "service moved to Squarespace without dynamic DNS"),
    ("map", "2024-10-16"): ("superseded", "imported as a map dashboard"),
    ("panel_iframe", "2024-10-16"): ("superseded", "imported as a dashboard"),
    ("dte_energy_bridge", "2024-12-05"): ("defunct", "no supported devices; fails on internet access"),
    ("simulated", "2024-12-06"): ("unstated", "deprecated earlier; reason not in removal PR"),
    ("stookalert", "2024-12-09"): ("defunct", "upstream data source no longer updated"),
    ("rtsp_to_webrtc", "2025-05-08"): ("superseded", "go2rtc replaces it"),
    ("mercury_nz", "2025-08-10"): ("alias_removed", "virtual integration of opower"),
    ("aps", "2025-08-26"): ("alias_removed", "virtual integration of opower"),
    ("google_gemini", "2025-09-11"): ("restructure", "virtual integration removed in the rename to Google Gemini"),
    ("vultr", "2025-10-03"): ("defunct", "API v1 offline since September 2023"),
    ("flick_electric", "2025-10-30"): ("defunct", "customers moved to Meridian; API non-functional"),
    ("enmax", "2025-11-03"): ("alias_removed", "virtual integration of opower"),
    ("duke_energy", "2026-02-27"): ("defunct", "auth change broke it; core team chose not to fix"),
    ("dropbox", "2026-03-31"): ("reverted", "pulled before release"),
    ("vlc", "2026-07-30"): ("rule_noncompliant", "relies on the deprecated Core installation method"),
    ("portlandgeneral", "2026-08-23"): ("alias_removed", "virtual integration of opower"),
    ("de_dietrich", "2026-09-29"): ("restructure", "never released; merged with Remeha modbus"),
    ("tensorflow", "2025-10-29"): ("rule_noncompliant", "cannot be used on supported installation types"),
    ("sms", "2025-10-29"): ("rule_noncompliant", "cannot be used on supported installation types"),
    ("pandora", "2025-10-29"): ("rule_noncompliant", "cannot be used on supported installation types"),
    ("snips", "2025-10-29"): ("rule_noncompliant", "cannot be used on supported installation types"),
    ("eddystone_temperature", "2025-10-29"): ("rule_noncompliant", "cannot be used on supported installation types"),
    ("dlib_face_detect", "2025-10-29"): ("rule_noncompliant", "cannot be used on supported installation types"),
    ("dlib_face_identify", "2025-10-29"): ("rule_noncompliant", "cannot be used on supported installation types"),
    ("decora", "2025-10-29"): ("rule_noncompliant", "cannot be used on supported installation types"),
    ("gstreamer", "2025-10-29"): ("rule_noncompliant", "cannot be used on supported installation types"),
    ("cups", "2025-10-30"): ("rule_noncompliant", "cannot be used on supported installation types"),
    ("keyboard", "2025-10-30"): ("rule_noncompliant", "cannot be used on supported installation types"),
    ("lirc", "2025-10-30"): ("rule_noncompliant", "cannot be used on supported installation types"),
    ("rpi_camera", "2025-11-25"): ("rule_noncompliant", "needs system packages unavailable on supported installation types"),
    ("bluetooth_tracker", "2025-11-25"): ("rule_noncompliant", "needs system packages unavailable on supported installation types"),
    ("yr", "2020-08-25"): ("firm_request", "removed after a request from yr.no (rule matched 'not allowed')"),
    ("updater", "2022-03-31"): ("superseded", "replaced by the analytics integration"),
    ("ultraloq", "2023-07-17"): ("alias_removed", "virtual integration removed"),
    ("national_grid_us", "2026-05-21"): ("alias_removed", "virtual integration removed"),
    ("etherscan", "2026-09-29"): ("defunct", "Etherscan shut API v1; a fix was blocked by ADR-0007 (config flow first)"),
}
REASON = {"deprecated_unstated": "unstated"}

ev = list(csv.DictReader(open(os.path.join(out, "home-assistant-events.csv"))))
pr = {r["pr"]: r for r in csv.DictReader(open(os.path.join(out, "home-assistant-pr-text.csv")))}
subj = {r["commit"]: r["subject"] for r in csv.DictReader(open(os.path.join(out, "home-assistant-exits-raw.csv")))}
rows = []
for e in ev:
    if e["event"] != "delete":
        continue
    p = pr.get(e["pr"], {})
    text = " ".join([subj.get(e["commit"], ""), p.get("title", ""), p.get("description", "")])
    reason, ev_txt = "unstated", ""
    for name, rx in RULES:
        m = re.search(rx, text, re.I)
        if m:
            reason, ev_txt = REASON.get(name, name), m.group(0)
            if name == "deprecated_unstated":
                reason = "unstated"
            break
    method = "rule"
    if (e["adapter_id"], e["date"]) in HAND:
        reason, ev_txt = HAND[(e["adapter_id"], e["date"])]
        method = "hand"
    lab = p.get("labels", "")
    rows.append(dict(platform="home-assistant", adapter_id=e["adapter_id"], exit_date=e["date"], reason=reason,
                     marked_date="", marked_by=p.get("author", ""),
                     detail=f"{method}: '{ev_txt}'" + ("; quality scale " + re.search(r"Quality Scale: ([^|]+)", lab).group(1) if "Quality Scale" in lab else ""),
                     source=f"#{e['pr']}" if e["pr"] else f"commit {e['commit'][:9]}"))
os.makedirs(os.path.join(out, "curated"), exist_ok=True)
with open(os.path.join(out, "curated", "home-assistant-exit-reasons.csv"), "w", newline="") as f:
    w = csv.DictWriter(f, list(rows[0])); w.writeheader(); w.writerows(rows)
from collections import Counter
print(Counter(r["reason"] for r in rows).most_common())
