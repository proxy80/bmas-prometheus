#!/usr/bin/env bash
set -euo pipefail
SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)"
APP_DIR="${PROMETHEUS_HOME:-${BMAS_HOME:-$SCRIPT_DIR}}"
LOG_DIR="${BMAS_LOG_DIR:-${APP_DIR}/logs}"
LOG_FILE="${BMAS_MCP_LOG:-${LOG_DIR}/blender_mcp_8088.log}"

mkdir -p "$LOG_DIR"
pkill -f "blender_mcp_(launcher|http_8088)\.py" || true
: > "$LOG_FILE"
sudo systemctl daemon-reload
sudo systemctl restart blender-mcp-8088.service
sleep 2
systemctl status blender-mcp-8088.service --no-pager -l
curl -s http://127.0.0.1:8088/api/version && echo ""
