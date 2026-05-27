#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "$0")/../mcp-server"
python3 -m pytest
