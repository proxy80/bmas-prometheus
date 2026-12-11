#!/usr/bin/env bash
# Bare Metal Applied Science LLC - Project Prometheus v1.3.0 Pre-Flight & Installer
# Proprietary & Confidential - All Rights Reserved

set -euo pipefail

SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)"
TARGET_DIR="${PROMETHEUS_HOME:-${BMAS_HOME:-/opt/bmas-prometheus}}"
WHEELS_DIR=""
CHECK_ONLY=0
BIND_HOST="${BMAS_BIND_HOST:-::}"
CONFIGURE_NETWORK=0

while [ "$#" -gt 0 ]; do
    case "$1" in
        --wheels-dir)
            WHEELS_DIR="${2:?Missing argument for --wheels-dir}"
            shift 2
            ;;
        --check-only)
            CHECK_ONLY=1
            shift
            ;;
        --target-dir)
            TARGET_DIR="${2:?Missing argument for --target-dir}"
            shift 2
            ;;
        --bind-host)
            BIND_HOST="${2:?Missing argument for --bind-host}"
            shift 2
            ;;
        --configure-network)
            CONFIGURE_NETWORK=1
            shift
            ;;
        *)
            echo "[ERROR] Unknown option: $1" >&2
            exit 2
            ;;
    esac
done

export PROMETHEUS_HOME="$TARGET_DIR"
export BMAS_HOME="$TARGET_DIR"

echo "=== Project Prometheus v1.3.0 Pre-Flight Check ==="
echo "Source Dir : $SCRIPT_DIR"
echo "Target Dir : $TARGET_DIR"

ARCH="$(uname -m)"
OS_PRETTY="$(grep -E '^PRETTY_NAME=' /etc/os-release 2>/dev/null | cut -d= -f2- | tr -d '"' || uname -s)"
MEM_GB="$(awk '/MemTotal:/ {printf "%.1f", $2/1024/1024}' /proc/meminfo 2>/dev/null || echo "0.0")"
AVX2_OK="NO"
if grep -qw avx2 /proc/cpuinfo 2>/dev/null; then
    AVX2_OK="YES"
fi

GLIBC_VER="$(ldd --version 2>/dev/null | head -n1 | awk '{print $NF}')"
if [ -z "$GLIBC_VER" ] && command -v getconf >/dev/null 2>&1; then
    GLIBC_VER="$(getconf GNU_LIBC_VERSION 2>/dev/null | awk '{print $2}')"
fi

GPU_INFO="None detected"
if command -v nvidia-smi >/dev/null 2>&1; then
    GPU_INFO="$(nvidia-smi --query-gpu=name,memory.total --format=csv,noheader 2>/dev/null | head -n1 || true)"
    [ -z "$GPU_INFO" ] && GPU_INFO="NVIDIA GPU present (nvidia-smi query empty)"
fi

echo "OS         : ${OS_PRETTY:-Unknown}"
echo "Arch       : ${ARCH}"
echo "AVX2       : ${AVX2_OK}"
echo "Total RAM  : ${MEM_GB} GiB"
echo "NVIDIA GPU : ${GPU_INFO}"
echo "glibc      : ${GLIBC_VER:-unknown}"

if [ "$ARCH" != "x86_64" ]; then
    echo "[WARN] Expected x86_64 architecture; detected $ARCH."
fi
if [ "$AVX2_OK" != "YES" ]; then
    echo "[WARN] CPU AVX2 flag not detected; MoE/inference kernels may run degraded."
fi

if echo "${OS_PRETTY}" | grep -qiE "Red Hat Enterprise Linux 9|Rocky Linux 9"; then
    echo "[INFO] RHEL 9 / Rocky 9 target detected (baseline glibc 2.34). Ensure compiled .so extensions target glibc <= 2.34."
elif [ -n "$GLIBC_VER" ]; then
    MAJOR_MINOR="$(echo "$GLIBC_VER" | awk -F. '{printf "%d%02d", $1, $2}')"
    if [ "$MAJOR_MINOR" -lt 234 ]; then
        echo "[WARN] System glibc ($GLIBC_VER) is older than RHEL 9 / Rocky 9 baseline (2.34); rebuild Cython .so modules locally if needed."
    fi
fi

echo "--- Mount & noexec Audit ---"
for check_path in /home "$TARGET_DIR"; do
    probe_path="$check_path"
    while [ ! -e "$probe_path" ] && [ "$probe_path" != "/" ]; do
        probe_path="$(dirname -- "$probe_path")"
    done
    mount_line="$(df -P "$probe_path" 2>/dev/null | tail -n1 | awk '{print $6}')"
    mount_opts="$(awk -v mp="$mount_line" '$2 == mp {print $4; exit}' /proc/mounts 2>/dev/null || true)"
    if echo ",${mount_opts}," | grep -q ",noexec,"; then
        echo "[WARN] Mount for ${check_path} (${mount_line:-/}) has 'noexec' set (${mount_opts}). Do not run binaries/venvs from noexec mounts (such as /home)."
    else
        echo "[OK]   Mount for ${check_path} (${mount_line:-/}) allows execution (${mount_opts:-rw})."
    fi
done


echo "--- Multi-Home NIC / VLAN / IPv6 Audit ---"
echo "Bind Host  : ${BIND_HOST} (dual-stack :: covers all IPv4/IPv6 NICs & VLANs)"
if command -v ip >/dev/null 2>&1; then
    ip -br addr show | grep -v '^lo ' | sed 's/^/  NIC: /' || true
    VLAN_LINES="$(ip -d link show type vlan 2>/dev/null | awk '/^[0-9]+:/{iface=$2} /vlan protocol/{print "  VLAN: " iface " " $0}' || true)"
    [ -n "$VLAN_LINES" ] && echo "$VLAN_LINES" || echo "  VLAN: none currently configured (use bmas_net_manager.sh to add 802.1Q VLANs)"
fi
if [ -f /proc/sys/net/ipv6/conf/all/disable_ipv6 ] && [ "$(cat /proc/sys/net/ipv6/conf/all/disable_ipv6)" = "1" ]; then
    echo "[WARN] IPv6 is disabled in kernel sysctl; consider --bind-host 0.0.0.0 if IPv6 is intentionally off."
fi

echo "--- SELinux & fapolicyd Audit ---"
if command -v getenforce >/dev/null 2>&1; then
    SE_MODE="$(getenforce 2>/dev/null || true)"
    echo "SELinux Mode: ${SE_MODE}"
    if [ "$SE_MODE" = "Enforcing" ]; then
        echo "[ACTION] SELinux is Enforcing. Run as root to label ${TARGET_DIR} and allow network bind if needed:"
        echo "         semanage fcontext -a -t bin_t '${TARGET_DIR}(/.*)?'"
        echo "         restorecon -Rv '${TARGET_DIR}'"
        echo "         setsebool -P nis_enabled on"
    fi
else
    echo "SELinux Mode: not installed / N/A"
fi

if command -v fapolicyd-cli >/dev/null 2>&1 || systemctl is-active --quiet fapolicyd 2>/dev/null; then
    echo "fapolicyd   : active / present"
    echo "[ACTION] If fapolicyd blocks ${TARGET_DIR} or venv binaries, trust the path as root:"
    echo "         fapolicyd-cli --file add '${TARGET_DIR}'"
    echo "         fapolicyd-cli --update"
else
    echo "fapolicyd   : inactive / not present"
fi

if ! command -v python3 >/dev/null 2>&1; then
    echo "[ERROR] python3 is required." >&2
    exit 1
fi
PY_VER="$(python3 -c 'import sys; print(".".join(map(str, sys.version_info[:3])))')"
echo "Python3    : ${PY_VER}"

if [ "$CHECK_ONLY" -eq 1 ]; then
    echo "=== --check-only complete (no changes made) ==="
    exit 0
fi

mkdir -p "$TARGET_DIR"
if [ "$SCRIPT_DIR" != "$TARGET_DIR" ]; then
    cp -a "$SCRIPT_DIR/." "$TARGET_DIR/"
fi

VENV_DIR="$TARGET_DIR/venv"
if [ ! -d "$VENV_DIR" ]; then
    if ! python3 -m venv "$VENV_DIR"; then
        echo "[ERROR] Failed to create venv at $VENV_DIR. Install python3-venv or use a pre-provisioned isolated venv (PEP 668 compliant)." >&2
        exit 1
    fi
fi

PIP_OFFLINE_ARGS=()
if [ -n "$WHEELS_DIR" ]; then
    PIP_OFFLINE_ARGS=(--no-index --find-links="$WHEELS_DIR")
fi

"$VENV_DIR/bin/python" -m pip install --upgrade pip --no-input "${PIP_OFFLINE_ARGS[@]}"
if [ -f "$TARGET_DIR/requirements.txt" ]; then
    "$VENV_DIR/bin/pip" install "${PIP_OFFLINE_ARGS[@]}" -r "$TARGET_DIR/requirements.txt"
fi

cat <<NET_EOF > "$TARGET_DIR/network.env"
BMAS_BIND_HOST=${BIND_HOST}
BMAS_CONTROLLER_PORT=${BMAS_CONTROLLER_PORT:-5000}
BMAS_ENGINE_PORT=${BMAS_ENGINE_PORT:-8000}
NET_EOF
echo "[OK] Persisted dual-stack network config to $TARGET_DIR/network.env"

if [ "$CONFIGURE_NETWORK" -eq 1 ] && [ -x "$TARGET_DIR/bmas_net_manager.sh" ]; then
    "$TARGET_DIR/bmas_net_manager.sh"
fi

mkdir -p "$TARGET_DIR/systemd"
cat <<UNIT_EOF > "$TARGET_DIR/systemd/blender-mcp-8088.service"
[Unit]
Description=BMAS Prometheus v1.3.0 Blender HTTP MCP Bridge on Port 8088
After=network-online.target blender-mcp-container.service
Wants=network-online.target

[Service]
Type=simple
User=${SUDO_USER:-$USER}
WorkingDirectory=${TARGET_DIR}
ExecStart=${VENV_DIR}/bin/python3 ${TARGET_DIR}/blender_mcp_launcher.py
Restart=always
RestartSec=2
StandardOutput=append:${TARGET_DIR}/blender_mcp_http_8088.log
StandardError=append:${TARGET_DIR}/blender_mcp_http_8088.log

[Install]
WantedBy=multi-user.target
UNIT_EOF

cat <<UNIT_EOF > "$TARGET_DIR/systemd/blender-mcp-container.service"
[Unit]
Description=BMAS Prometheus v1.3.0 Blender MCP LXC Container & Blender Runtime
After=network-online.target lxd.service
Wants=network-online.target lxd.service
Before=blender-mcp-8088.service

[Service]
Type=oneshot
RemainAfterExit=yes
ExecStart=/usr/local/bin/ensure-blender-mcp.sh
ExecStop=/bin/true

[Install]
WantedBy=multi-user.target
UNIT_EOF
echo "[OK] Generated Blender MCP systemd unit templates in $TARGET_DIR/systemd/"

# Preflight check for BMAS Media / MP4 Previewer (CPU-only ffmpeg muxing)
if command -v ffmpeg >/dev/null 2>&1; then
    echo "[OK] ffmpeg detected: $(ffmpeg -version | head -n 1)"
else
    echo "[WARN] ffmpeg not found — BMAS Media / MP4 Previewer requires ffmpeg for live MP4 & audio muxing."
    echo "       Install via: sudo apt install -y ffmpeg   (Ubuntu/Debian) or   sudo dnf install -y ffmpeg   (RHEL/Rocky 9)"
fi

echo "=== Project Prometheus v1.3.0 installed at $TARGET_DIR ==="
