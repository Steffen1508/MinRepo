#!/usr/bin/env bash
# Holder DuckDNS-domænet opdateret med maskinens offentlige IP (nyttigt hvis IP'en kan skifte – især i B.5).
# crontab -e:   */5 * * * * DUCKDNS_TOKEN=xxx DUCKDNS_DOMAIN=steffen-ai /opt/duckdns-update.sh
set -euo pipefail
: "${DUCKDNS_TOKEN:?}" "${DUCKDNS_DOMAIN:?}"
# Tom ip= betyder: brug den IP requesten kommer fra
curl -fsS "https://www.duckdns.org/update?domains=${DUCKDNS_DOMAIN}&token=${DUCKDNS_TOKEN}&ip=" && echo
