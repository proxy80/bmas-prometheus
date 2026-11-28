#!/usr/bin/env bash
# Bare Metal Applied Science LLC - Project Prometheus v1.2.0 Launcher
# Proprietary & Confidential - All Rights Reserved

set -euo pipefail

SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)"
export PROMETHEUS_HOME="${PROMETHEUS_HOME:-${BMAS_HOME:-$SCRIPT_DIR}}"
export BMAS_HOME="${BMAS_HOME:-$PROMETHEUS_HOME}"

cd "$PROMETHEUS_HOME"

# Load persisted dual-stack / multi-home bind settings if present
if [ -f "$PROMETHEUS_HOME/network.env" ]; then
    set -a
    # shellcheck disable=SC1091
    source "$PROMETHEUS_HOME/network.env"
    set +a
fi

export BMAS_BIND_HOST="${BMAS_BIND_HOST:-${BMAS_HOST:-::}}"
export BMAS_CONTROLLER_PORT="${BMAS_CONTROLLER_PORT:-5000}"
export BMAS_ENGINE_PORT="${BMAS_ENGINE_PORT:-8000}"

if [ -x "$PROMETHEUS_HOME/venv/bin/python" ]; then
    PYTHON_BIN="$PROMETHEUS_HOME/venv/bin/python"
elif [ -x "$PROMETHEUS_HOME/.venv/bin/python" ]; then
    PYTHON_BIN="$PROMETHEUS_HOME/.venv/bin/python"
else
    PYTHON_BIN="$(command -v python3)"
fi

exec "$PYTHON_BIN" "$PROMETHEUS_HOME/prometheus_server.py" "$@"
