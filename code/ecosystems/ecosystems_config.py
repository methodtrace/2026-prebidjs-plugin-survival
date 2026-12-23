"""Per-ecosystem rules for module_events.py. Curated lists carry the evidence in their notes."""
import re

OTEL_KINDS = ("exporter", "receiver", "processor", "extension", "connector")
# directories that hold several components one level down (extension/observer/k8sobserver, ...)
OTEL_GROUPS = {"extension/encoding", "extension/observer", "extension/storage", "extension/tailstorage",
               "extension/fleettracker", "extension/dbauth"}


def otel_key(path):
    parts = path.split("/")
    if len(parts) < 3 or parts[0] not in OTEL_KINDS:
        return None
    if "/".join(parts[:2]) in OTEL_GROUPS and len(parts) >= 4:
        return "/".join(parts[:3]), "/".join(parts[3:])
    return "/".join(parts[:2]), "/".join(parts[2:])


TELEGRAF_KINDS = ("inputs", "outputs", "processors", "aggregators")


def telegraf_key(path):
    parts = path.split("/")
    if parts[0] == "plugins" and len(parts) >= 4 and parts[1] in TELEGRAF_KINDS:
        return f"{parts[1]}/{parts[2]}", "/".join(parts[3:])
    # 2015 layout: plugins/<input>/ and outputs/<output>/ before the January 2016 split
    if parts[0] == "plugins" and len(parts) >= 3 and parts[1] not in TELEGRAF_KINDS + (
            "parsers", "serializers", "secretstores", "common", "all"):
        return f"inputs/{parts[1]}", "/".join(parts[2:])
    if parts[0] == "outputs" and len(parts) >= 3:
        return f"outputs/{parts[1]}", "/".join(parts[2:])
    return None


def telegraf_counts(rel):
    return "/" not in rel and rel.endswith(".go") and not rel.endswith("_test.go")


def ha_key(path):
    parts = path.split("/")
    if len(parts) >= 4 and parts[0] == "homeassistant" and parts[1] == "components":
        return parts[2], "/".join(parts[3:])
    return None


CONFIG = {
    "ha": dict(
        # an integration is a package homeassistant/components/<domain>/ with an __init__.py; virtual
        # integrations (a manifest.json alone, pointing at another integration) are not code and never count
        platform="home-assistant", ref="dev", key=ha_key,
        counts=lambda rel: rel == "__init__.py",
        marker=lambda rel: rel == "__init__.py",
        exclude=set(),
        renames={
            ("httpinterface", "http"): "removed and added in one commit; domain renamed or replaced",
            ("motor", "rollershutter"): "removed and added in one commit; domain renamed or replaced",
            ("insteon_plm", "insteon"): "removed and added in one commit; domain renamed or replaced",
            ("air_pollutants", "air_quality"): "removed and added in one commit; domain renamed or replaced",
            ("firetv", "androidtv"): "removed and added in one commit; domain renamed or replaced",
            ("pollen", "iqvia"): "removed and added in one commit; domain renamed or replaced",
            ("ritassist", "fleetgo"): "removed and added in one commit; domain renamed or replaced",
            ("synologydsm", "synology_dsm"): "removed and added in one commit; domain renamed or replaced",
            ("zigbee", "xbee"): "removed and added in one commit; domain renamed or replaced",
            ("zwave_mqtt", "ozw"): "removed and added in one commit; domain renamed or replaced",
            ("resolution_center", "repairs"): "removed and added in one commit; domain renamed or replaced",
            ("image", "image_upload"): "removed and added in one commit; domain renamed or replaced",
            ("voice_assistant", "assist_pipeline"): "removed and added in one commit; domain renamed or replaced",
            ("safe_mode", "recovery_mode"): "removed and added in one commit; domain renamed or replaced",
            ("aeptexas", "aep_texas"): "removed and added in one commit; domain renamed or replaced",
            ("aepohio", "aep_ohio"): "removed and added in one commit; domain renamed or replaced",
            ("lgthinq", "lg_thinq"): "removed and added in one commit; domain renamed or replaced",
            ("s3", "aws_s3"): "removed and added in one commit; domain renamed or replaced",
            ("amazon_devices", "alexa_devices"): "removed and added in one commit; domain renamed or replaced",
            ("nintendo_parental", "nintendo_parental_controls"): "removed and added in one commit; domain renamed or replaced",
            ("sunricher_dali_center", "sunricher_dali"): "removed and added in one commit; domain renamed or replaced",
            ("midea_lan", "midea"): "removed and added in one commit; domain renamed or replaced",
            ("spin_ble", "exicom_spin_ble"): "removed and added in one commit; domain renamed or replaced",
        },
        new_identity={("garage_door", "2026-03-09"): "new garage_door integration reuses the name of the entity domain removed in 2016"},
        artifacts={},
    ),
    "otel": dict(
        platform="otel-contrib", ref="main", key=otel_key,
        counts=lambda rel: rel == "go.mod",
        marker=lambda rel: rel in ("metadata.yaml", "factory.go"),
        exclude={"extension/internal"},
        renames={
            ("extension/jmxmetricsextension", "extension/jmxmetricextension"): "renamed inside #1182 (squash body: rename package to jmxmetricextension)",
            ("extension/jmxmetricextension", "receiver/jmxreceiver"): "relocated to a receiver, #1357 (Migrate JMX Metric Extension to JMX Receiver)",
            ("extension/awsxrayproxy", "extension/awsproxy"): "renamed inside #5747 (squash body: Rename to awsproxy)",
            ("processor/logdeduplicationprocessor", "processor/logdedupprocessor"): "renamed, #34572 (Make processor name consistent)",
        },
        artifacts={},
    ),
    "telegraf": dict(
        platform="telegraf", ref="master", key=telegraf_key,
        counts=telegraf_counts, marker=telegraf_counts,
        exclude={"inputs/all", "outputs/all", "processors/all", "aggregators/all"},
        renames={
            ("inputs/dns", "inputs/dns_query"): "renamed the same day it was added (dns_query plugin fixups)",
            ("inputs/ipmi", "inputs/ipmi_sensor"): "renamed the same day it was added",
            ("processors/s2_geo", "processors/s2geo"): "directory renamed to match the plugin name",
            ("processors/noop", "processors/filter"): "noop processor converted to the filter processor, #14330",
            ("inputs/jolokia2", "inputs/jolokia2_agent"): "split into jolokia2_agent and jolokia2_proxy, #11637; agent keeps the identity",
            ("inputs/github_webhooks", "inputs/webhooks"): "github and rollbar webhooks folded into one webhooks plugin; github keeps the identity",
        },
        artifacts={},
    ),
}
