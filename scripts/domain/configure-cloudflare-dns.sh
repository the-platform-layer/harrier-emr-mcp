#!/usr/bin/env bash
set -euo pipefail

DOMAIN="${DOMAIN:-theplatformlayer.com}"
CLOUDFLARE_API_BASE="${CLOUDFLARE_API_BASE:-https://api.cloudflare.com/client/v4}"
TTL="${TTL:-1}"
PROXIED="${PROXIED:-false}"
APPLY="${APPLY:-0}"

declare -a RECORDS=(
  "harrier:harrier-site.pages.dev"
  "docs.harrier:harrier-docs.pages.dev"
)

require_var() {
  local name="$1"
  if [[ -z "${!name:-}" ]]; then
    printf "Missing required environment variable: %s\n" "$name" >&2
    exit 1
  fi
}

request() {
  local method="$1"
  local url="$2"
  local payload="${3:-}"
  if [[ -n "$payload" ]]; then
    curl -fsS -X "$method" "$url" \
      -H "Authorization: Bearer ${CLOUDFLARE_API_TOKEN}" \
      -H "Content-Type: application/json" \
      --data "$payload"
  else
    curl -fsS -X "$method" "$url" \
      -H "Authorization: Bearer ${CLOUDFLARE_API_TOKEN}"
  fi
}

record_id() {
  local name="$1"
  local url="${CLOUDFLARE_API_BASE}/zones/${CLOUDFLARE_ZONE_ID}/dns_records?type=CNAME&name=${name}.${DOMAIN}"
  request GET "$url" | python3 -c '
import json, sys
payload = json.load(sys.stdin)
records = payload.get("result") or []
print(records[0]["id"] if records else "")
'
}

printf "Cloudflare DNS CNAME plan\n"
printf "Domain:  %s\n" "$DOMAIN"
printf "TTL:     %s\n" "$TTL"
printf "Proxied: %s\n" "$PROXIED"
printf "Apply:   %s\n\n" "$APPLY"

if [[ "$APPLY" != "1" ]]; then
  for item in "${RECORDS[@]}"; do
    name="${item%%:*}"
    target="${item#*:}"
    printf "DRY RUN: set CNAME %s.%s -> %s\n" "$name" "$DOMAIN" "$target"
  done
  printf "\nSet APPLY=1 with CLOUDFLARE_API_TOKEN and CLOUDFLARE_ZONE_ID to apply.\n"
  exit 0
fi

require_var CLOUDFLARE_API_TOKEN
require_var CLOUDFLARE_ZONE_ID

for item in "${RECORDS[@]}"; do
  name="${item%%:*}"
  target="${item#*:}"
  fqdn="${name}.${DOMAIN}"
  payload="{\"type\":\"CNAME\",\"name\":\"${name}\",\"content\":\"${target}\",\"ttl\":${TTL},\"proxied\":${PROXIED}}"
  existing_id="$(record_id "$name")"

  if [[ -n "$existing_id" ]]; then
    url="${CLOUDFLARE_API_BASE}/zones/${CLOUDFLARE_ZONE_ID}/dns_records/${existing_id}"
    printf "Updating CNAME %s -> %s...\n" "$fqdn" "$target"
    request PUT "$url" "$payload" >/dev/null
  else
    url="${CLOUDFLARE_API_BASE}/zones/${CLOUDFLARE_ZONE_ID}/dns_records"
    printf "Creating CNAME %s -> %s...\n" "$fqdn" "$target"
    request POST "$url" "$payload" >/dev/null
  fi
  printf "Done: %s\n\n" "$fqdn"
done
