#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "$0")/../mcp-server"
python -m harrier_mcp.server

