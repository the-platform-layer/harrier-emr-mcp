#!/usr/bin/env bash
set -euo pipefail

DOMAIN="${DOMAIN:-theplatformlayer.com}"
CLOUDFLARE_API_BASE="${CLOUDFLARE_API_BASE:-https://api.cloudflare.com/client/v4}"
APPLY="${APPLY:-0}"

declare -a PROJECTS=(
  "harrier-site:harrier.${DOMAIN}"
  "harrier-docs:docs.harrier.${DOMAIN}"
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

printf "Cloudflare Pages custom domain plan\n"
printf "Domain: %s\n" "$DOMAIN"
printf "Apply:  %s\n\n" "$APPLY"

if [[ "$APPLY" != "1" ]]; then
  for item in "${PROJECTS[@]}"; do
    project="${item%%:*}"
    hostname="${item#*:}"
    printf "DRY RUN: add custom domain %s to Pages project %s\n" "$hostname" "$project"
  done
  printf "\nSet APPLY=1 with CLOUDFLARE_API_TOKEN and CLOUDFLARE_ACCOUNT_ID to apply.\n"
  exit 0
fi

require_var CLOUDFLARE_API_TOKEN
require_var CLOUDFLARE_ACCOUNT_ID

for item in "${PROJECTS[@]}"; do
  project="${item%%:*}"
  hostname="${item#*:}"
  encoded_project="${project}"
  url="${CLOUDFLARE_API_BASE}/accounts/${CLOUDFLARE_ACCOUNT_ID}/pages/projects/${encoded_project}/domains"
  payload="{\"name\":\"${hostname}\"}"

  printf "Adding custom domain %s to Pages project %s...\n" "$hostname" "$project"
  if request POST "$url" "$payload"; then
    printf "\nAdded or requested: %s\n\n" "$hostname"
  else
    printf "\nCloudflare request failed for %s. If it already exists, inspect the Pages project before retrying.\n" "$hostname" >&2
    exit 1
  fi
done
