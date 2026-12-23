# Repo specs for the 16-ecosystem screen. E and E2 are the clone folders.
E=${E:-./clones}; E2=${E2:-./clones2}
SPECS=(
 "prebid.js=$E2/prebid_Prebid.js.git|HEAD|^(?:modules/([^/]+?)BidAdapter\.(?:js|ts)|src/adapters/([^/]+)\.js)$"
 "pbs-go=$E2/prebid_prebid-server.git|HEAD|^adapters/([^/]+)/[^/]+\.go$"
 "otel=$E/open-telemetry_opentelemetry-collector-contrib.git|main|^(?:exporter|receiver|processor|extension|connector)/([^/]+)/"
 "telegraf=$E/influxdata_telegraf.git|master|^plugins/(?:inputs|outputs|processors|aggregators|parsers|serializers)/([^/]+)/"
 "home-assistant=$E/home-assistant_core.git|dev|^homeassistant/components/([^/]+)/"
 "activemerchant=$E2/activemerchant_active_merchant.git|HEAD|^lib/active_merchant/billing/gateways/([^/]+)\.rb$"
 "superset=$E2/apache_superset.git|HEAD|^superset/db_engine_specs/([^/_][^/]*)\.py$"
 "authjs=$E2/nextauthjs_next-auth.git|HEAD|^(?:packages/core/src|packages/next-auth/src|src)/providers/([^/.]+)\.(?:js|ts)$"
 "segment=$E2/segmentio_analytics.js-integrations.git|HEAD|^integrations/([^/]+)/"
 "rudderstack=$E2/rudderlabs_rudder-transformer.git|HEAD|^src/(?:v0|cdk/v2)/destinations/([^/]+)/"
 "n8n=$E2/n8n-io_n8n.git|HEAD|^packages/nodes-base/nodes/([^/.]+)/"
 "airbyte=$E2/airbytehq_airbyte.git|HEAD|^airbyte-integrations/connectors/([^/]+)/"
 "llamaindex=$E2/run-llama_llama_index.git|HEAD|^llama-index-integrations/[^/]+/([^/]+)/"
 "langchain=$E2/langchain-ai_langchain.git|HEAD|^libs/partners/([^/]+)/"
 "coreboot=$E2/coreboot.git|main|^src/mainboard/([^/]+/[^/]+)/"
 "u-boot=$E2/u-boot.git|HEAD|^board/((?:[^/]+/)?[^/]+)/[^/]+$"
)
