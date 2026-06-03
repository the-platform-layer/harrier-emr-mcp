#!/usr/bin/env bash
set -euo pipefail

DOMAIN="${DOMAIN:-theplatformlayer.com}"
VERIFY_HTTPS="${VERIFY_HTTPS:-1}"

declare -a HOSTS=(
  "harrier.${DOMAIN}:harrier-site.pages.dev"
  "docs.harrier.${DOMAIN}:harrier-docs.pages.dev"
)

lookup_cname() {
  local host="$1"
  if command -v dig >/dev/null 2>&1; then
    dig "$host" CNAME +short
  else
    nslookup "$host" 2>/dev/null | awk '/canonical name =/ {print $NF}'
  fi
}

printf "Verifying Harrier domains for %s\n\n" "$DOMAIN"

failed=0
for item in "${HOSTS[@]}"; do
  host="${item%%:*}"
  expected="${item#*:}."
  cname="$(lookup_cname "$host" | tail -n 1)"

  if [[ "$cname" == "$expected" ]]; then
    printf "DNS OK:    %s -> %s\n" "$host" "$cname"
  else
    printf "DNS CHECK: %s expected %s but got %s\n" "$host" "$expected" "${cname:-<empty>}" >&2
    failed=1
  fi

  if [[ "$VERIFY_HTTPS" == "1" ]]; then
    if curl -fsSI --max-time 10 "https://${host}" >/dev/null; then
      printf "HTTPS OK:  https://%s\n" "$host"
    else
      printf "HTTPS CHECK: https://%s did not return a successful response yet\n" "$host" >&2
      failed=1
    fi
  fi
  printf "\n"
done

if [[ "$failed" == "1" ]]; then
  printf "One or more domain checks did not pass yet. DNS and SSL provisioning can take time.\n" >&2
  exit 1
fi

printf "All Harrier domain checks passed.\n"
