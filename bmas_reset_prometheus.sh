#!/usr/bin/env bash
# BMAS Prometheus Clean Reset & Restart Utility
# Usage: ./bmas_reset_prometheus.sh [--wipe-shm] [port]

set -euo pipefail

SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)"
APP_DIR="${PROMETHEUS_HOME:-${BMAS_HOME:-$SCRIPT_DIR}}"
WIPE_SHM=0
REQ_PORT=""

for arg in "$@"; do
    case "$arg" in
        --wipe-shm) WIPE_SHM=1 ;;
        [0-9]*)     REQ_PORT="$arg" ;;
    esac
done

echo "=================================================================="
echo "  BMAS PROMETHEUS — CLEAN RESET & RESTART"
echo "=================================================================="

# 1. Stop stale Prometheus & inference engine processes
echo "[1/4] Stopping Prometheus controller and active GGUF/Colibri engines..."
pkill -f "prometheus_server.py" 2>/dev/null || true
pkill -f "llama-server" 2>/dev/null || true
sleep 1

# 2. Reset logs (and optionally wipe /dev/shm RAM disk)
echo "[2/4] Resetting /tmp/colibri.log..."
: > /tmp/colibri.log
if [ "$WIPE_SHM" -eq 1 ]; then
    echo "      Wiping /dev/shm/colibri_models..."
    rm -rf /dev/shm/colibri_models/* 2>/dev/null || true
fi

# 3. Pick port (auto-avoid TRON on :5000 if occupied)
if [ -n "$REQ_PORT" ]; then
    PORT="$REQ_PORT"
elif [ -n "${BMAS_CONTROLLER_PORT:-}" ]; then
    PORT="$BMAS_CONTROLLER_PORT"
elif ss -tulpn 2>/dev/null | grep -q ':5000 '; then
    PORT="5050"
    echo "[3/4] Port 5000 is in use (TRON detected) — auto-selecting port :5050"
else
    PORT="5000"
    echo "[3/4] Port 5000 is free — selecting port :5000"
fi

# 4. Launch cleanly in background & verify
cd "$APP_DIR"
nohup env BMAS_CONTROLLER_PORT="$PORT" ./launch_prometheus.sh > "/tmp/prometheus_${PORT}.log" 2>&1 &
NEW_PID=$!
sleep 2

if curl -sf "http://127.0.0.1:${PORT}/api/network/interfaces" >/dev/null 2>&1; then
    echo "[4/4] [OK] Prometheus is live on http://$(hostname -s):${PORT} (PID: ${NEW_PID})"
else
    echo "[4/4] [FAIL] Prometheus did not respond on :${PORT}. Check /tmp/prometheus_${PORT}.log"
    exit 1
fi
echo "=================================================================="

# Auto-start Prometheus Smart Proxy (:8085) for Online Search gate
pkill -f "prometheus_proxy.py" 2>/dev/null || true
sleep 1
mkdir -p "${APP_DIR}/logs"
PROXY_PY="${APP_DIR}/venv/bin/python3"
[ -x "$PROXY_PY" ] || PROXY_PY="$(command -v python3)"
(cd "$APP_DIR" && nohup "$PROXY_PY" "${APP_DIR}/prometheus_proxy.py" --host 0.0.0.0 --port 8085 > "${APP_DIR}/logs/prometheus_proxy.log" 2>&1 &)
sleep 1
