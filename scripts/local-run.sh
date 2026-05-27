#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "$0")/../mcp-server"
export HARRIER_MCP_TRANSPORT="${HARRIER_MCP_TRANSPORT:-streamable-http}"
export HARRIER_MCP_HOST="${HARRIER_MCP_HOST:-127.0.0.1}"
export HARRIER_MCP_PORT="${HARRIER_MCP_PORT:-8000}"
export HARRIER_MCP_PATH="${HARRIER_MCP_PATH:-/mcp}"

python3 -m harrier_mcp.server
