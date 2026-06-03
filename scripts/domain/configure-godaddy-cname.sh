#!/usr/bin/env bash
set -euo pipefail

DOMAIN="${DOMAIN:-theplatformlayer.com}"
GODADDY_API_BASE="${GODADDY_API_BASE:-https://api.godaddy.com/v1}"
TTL="${TTL:-3600}"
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
  local name="$1"
  local target="$2"
  local url="${GODADDY_API_BASE}/domains/${DOMAIN}/records/CNAME/${name}"
  local payload="[{\"data\":\"${target}\",\"ttl\":${TTL}}]"

  curl -fsS -X PUT "$url" \
    -H "Authorization: sso-key ${GODADDY_API_KEY}:${GODADDY_API_SECRET}" \
    -H "Content-Type: application/json" \
    --data "$payload"
}

printf "GoDaddy CNAME plan\n"
printf "Domain: %s\n" "$DOMAIN"
printf "TTL:    %s\n" "$TTL"
printf "Apply:  %s\n\n" "$APPLY"

if [[ "$APPLY" != "1" ]]; then
  for item in "${RECORDS[@]}"; do
    name="${item%%:*}"
    target="${item#*:}"
    printf "DRY RUN: set CNAME %s.%s -> %s\n" "$name" "$DOMAIN" "$target"
  done
  printf "\nSet APPLY=1 with GODADDY_API_KEY and GODADDY_API_SECRET to apply.\n"
  exit 0
fi

require_var GODADDY_API_KEY
require_var GODADDY_API_SECRET

for item in "${RECORDS[@]}"; do
  name="${item%%:*}"
  target="${item#*:}"
  printf "Setting CNAME %s.%s -> %s...\n" "$name" "$DOMAIN" "$target"
  request "$name" "$target"
  printf "Done: %s.%s\n\n" "$name" "$DOMAIN"
done
