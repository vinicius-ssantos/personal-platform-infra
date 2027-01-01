#!/usr/bin/env bash
set -euo pipefail

ENV_FILE="${ENV_FILE:-.env}"
EXAMPLE_FILE="${EXAMPLE_FILE:-.env.example}"
ERRORS=0

required_keys=(
  GITHUB_UNIFIED_MCP_IMAGE
  DEPLOY_ORCHESTRATOR_MCP_IMAGE
  MCP_SOCIAL_IMAGE
  GITHUB_UNIFIED_MCP_BFF_IMAGE
  VOS_STUDIO_MCP_IMAGE
  VOS_STUDIO_BFF_IMAGE
  CENTRAL_MCP_GATEWAY_IMAGE
  REPO_RESEARCH_SIDECAR_IMAGE
  HIGGSFIELD_FACADE_IMAGE
  GITHUB_TOKEN
  MCP_BEARER_TOKEN
  MCP_SERVER_API_KEY
  SOCIAL_MCP_ACCESS_TOKEN
  PUBLIC_EDGE_TOKEN
  CENTRAL_MCP_GATEWAY_PUBLIC_BEARER_TOKEN
  CENTRAL_MCP_GATEWAY_SESSION_SECRET
  CENTRAL_MCP_GATEWAY_OWNER_LOGIN_PASSWORD_HASH
  CENTRAL_MCP_GATEWAY_OAUTH_ALLOWED_REDIRECT_URIS
  CENTRAL_MCP_GATEWAY_ADMIN_TOKEN
  GATEWAY_UPSTREAM_SANDBOX_URL
  SANDBOX_API_KEY
  REPO_RESEARCH_SIDECAR_API_KEY
  REPO_RESEARCH_GITHUB_TOKEN
  REPO_RESEARCH_ALLOWED_REPOSITORIES
  MCP_CODE_SANDBOX_REPO_PATH
)

if [[ ! -f "$ENV_FILE" ]]; then
  echo "ERROR: $ENV_FILE not found. Run: just env-init" >&2
  exit 1
fi

if [[ ! -f "$EXAMPLE_FILE" ]]; then
  echo "ERROR: $EXAMPLE_FILE not found." >&2
  exit 1
fi

# --- Encoding sanity check ---------------------------------------------------
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=./check-env-encoding.sh
source "$SCRIPT_DIR/check-env-encoding.sh"
check_env_encoding "$ENV_FILE"
ERRORS=$((ERRORS + ENCODING_ERRORS))

if [[ "$ERRORS" -gt 0 ]]; then
  echo ""
  echo "$ERRORS encoding problem(s) found in $ENV_FILE. Fix these before continuing — do not start services or push secrets to k3d/VPS with a corrupted .env." >&2
  exit 1
fi
# --- End encoding sanity check -----------------------------------------------

# Valor efetivo: como no Compose, o ambiente do processo (ex.: injetado pelo CAP)
# tem precedência sobre o arquivo de env, mesmo quando está definido e vazio.
effective_value() {
  local key="$1"
  if [[ -n "${!key+x}" ]]; then
    printf '%s' "${!key}"
  else
    grep -E "^${key}=" "$ENV_FILE" | tail -n 1 | cut -d= -f2- | tr -d '\r' || true
  fi
}

for key in "${required_keys[@]}"; do
  if [[ -z "${!key+x}" ]] && ! grep -Eq "^${key}=" "$ENV_FILE"; then
    echo "MISSING: $key"
    ERRORS=$((ERRORS + 1))
    continue
  fi

  value="$(effective_value "$key")"
  if [[ -z "$value" || "$value" == "change-me" || "$value" == "paste-"* ]]; then
    echo "DEFAULT: $key needs a real value"
    ERRORS=$((ERRORS + 1))
  fi
done

validate_json_array_of_strings() {
  local key="$1"
  local value
  value="$(effective_value "$key")"

  if [[ "$value" == \'*\' || "$value" == \"*\" ]]; then
    value="${value:1:${#value}-2}"
  fi

  if ! command -v jq >/dev/null 2>&1; then
    echo "WARN: jq is not installed; skipping JSON validation for $key"
    return 0
  fi

  if ! printf '%s' "$value" | jq -e 'type == "array" and all(.[]; type == "string")' >/dev/null; then
    echo "INVALID: $key must be a JSON array of strings, for example [\"owner/repo\"]"
    ERRORS=$((ERRORS + 1))
  fi
}

validate_json_array_of_strings REPO_RESEARCH_ALLOWED_REPOSITORIES

if [[ "$ERRORS" -gt 0 ]]; then
  echo ""
  echo "$ERRORS problem(s) found in $ENV_FILE. Fix them before starting services." >&2
  exit 1
fi

echo "$ENV_FILE OK."
