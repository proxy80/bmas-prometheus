#!/usr/bin/env bash
# Bare Metal Applied Science LLC - Project Prometheus v1.2.0
# Multi-Home NIC, 802.1Q VLAN, IPv6, and DHCP Manager (nmcli + netplan)
# Proprietary & Confidential - All Rights Reserved

set -euo pipefail

SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)"
PROMETHEUS_HOME="${PROMETHEUS_HOME:-${BMAS_HOME:-$SCRIPT_DIR}}"
NET_ENV="$PROMETHEUS_HOME/network.env"

detect_backend() {
    if command -v nmcli >/dev/null 2>&1 && systemctl is-active --quiet NetworkManager 2>/dev/null; then
        echo "nmcli"
    elif command -v netplan >/dev/null 2>&1 && [ -d /etc/netplan ]; then
        echo "netplan"
    else
        echo "none"
    fi
}

require_root() {
    if [ "$(id -u)" -ne 0 ]; then
        echo "[ERROR] Root privileges required to modify host NICs/VLANs. Re-run with: sudo $0" >&2
        return 1
    fi
}

show_status() {
    local backend
    backend="$(detect_backend)"
    echo "=================================================================="
    echo "  BMAS PROMETHEUS — MULTI-HOME / VLAN / IPv6 NETWORK STATUS"
    echo "=================================================================="
    echo "Network Backend : $backend"
    if [ -f "$NET_ENV" ]; then
        echo "network.env     : $(tr '\n' ' ' < "$NET_ENV")"
    else
        echo "network.env     : (default) BMAS_BIND_HOST=:: (dual-stack all NICs/VLANs)"
    fi
    echo "--- Active Interfaces (IPv4 & IPv6) ---"
    ip -br addr show | grep -v '^lo ' || true
    echo "--- Active 802.1Q VLANs ---"
    ip -d link show type vlan 2>/dev/null | awk '/^[0-9]+:/{iface=$2} /vlan protocol/{print iface, $0}' || echo "  (none)"
    echo "=================================================================="
}

add_vlan_nmcli() {
    local parent="$1" vlan_id="$2" v4_mode="$3" v4_cidr="$4" v4_gw="$5" v6_mode="$6" v6_cidr="$7" v6_gw="$8"
    local con_name="bmas-vlan-${parent}.${vlan_id}"
    local ifname="${parent}.${vlan_id}"

    nmcli connection delete "$con_name" >/dev/null 2>&1 || true
    local args=(connection add type vlan con-name "$con_name" ifname "$ifname" dev "$parent" id "$vlan_id")

    case "$v4_mode" in
        dhcp)     args+=(ipv4.method auto) ;;
        static)   args+=(ipv4.method manual ipv4.addresses "$v4_cidr"); [ -n "$v4_gw" ] && args+=(ipv4.gateway "$v4_gw") ;;
        disabled) args+=(ipv4.method disabled) ;;
    esac

    case "$v6_mode" in
        dhcp)     args+=(ipv6.method auto) ;;
        static)   args+=(ipv6.method manual ipv6.addresses "$v6_cidr"); [ -n "$v6_gw" ] && args+=(ipv6.gateway "$v6_gw") ;;
        disabled) args+=(ipv6.method disabled) ;;
    esac

    nmcli "${args[@]}"
    nmcli connection up "$con_name"
    echo "[OK] VLAN $ifname ($con_name) created and brought up via NetworkManager."
}

add_vlan_netplan() {
    local parent="$1" vlan_id="$2" v4_mode="$3" v4_cidr="$4" v4_gw="$5" v6_mode="$6" v6_cidr="$7" v6_gw="$8"
    local ifname="${parent}.${vlan_id}"
    local cfg="/etc/netplan/90-bmas-vlan-${parent}-${vlan_id}.yaml"

    {
        echo "network:"
        echo "  version: 2"
        echo "  vlans:"
        echo "    ${ifname}:"
        echo "      id: ${vlan_id}"
        echo "      link: ${parent}"
        [ "$v4_mode" = "dhcp" ] && echo "      dhcp4: true" || echo "      dhcp4: false"
        [ "$v6_mode" = "dhcp" ] && echo "      dhcp6: true" || echo "      dhcp6: false"
        if [ "$v4_mode" = "static" ] || [ "$v6_mode" = "static" ]; then
            echo "      addresses:"
            [ "$v4_mode" = "static" ] && echo "        - ${v4_cidr}"
            [ "$v6_mode" = "static" ] && echo "        - ${v6_cidr}"
        fi
        if [ -n "$v4_gw" ] || [ -n "$v6_gw" ]; then
            echo "      routes:"
            [ -n "$v4_gw" ] && echo "        - to: default" && echo "          via: ${v4_gw}"
            [ -n "$v6_gw" ] && echo "        - to: '::/0'" && echo "          via: ${v6_gw}"
        fi
    } > "$cfg"
    chmod 600 "$cfg"
    netplan apply
    echo "[OK] VLAN $ifname applied via Netplan ($cfg)."
}

add_vlan_interactive() {
    require_root || return 1
    local backend
    backend="$(detect_backend)"
    if [ "$backend" = "none" ]; then
        echo "[ERROR] Neither active NetworkManager (nmcli) nor Netplan detected." >&2
        return 1
    fi

    echo "--- Available Physical Interfaces ---"
    ip -br link show | awk '$1 != "lo" && $1 !~ /@/ {print "  " $1 " (" $2 ")"}'
    read -rp "Parent NIC (e.g. eth0, ens3f0, enp5s0): " parent
    read -rp "802.1Q VLAN ID (1-4094): " vlan_id
    if ! [[ "$vlan_id" =~ ^[0-9]+$ ]] || [ "$vlan_id" -lt 1 ] || [ "$vlan_id" -gt 4094 ]; then
        echo "[ERROR] Invalid VLAN ID." >&2
        return 1
    fi

    read -rp "IPv4 mode [dhcp/static/disabled] (default: dhcp): " v4_mode
    v4_mode="${v4_mode:-dhcp}"
    local v4_cidr="" v4_gw=""
    if [ "$v4_mode" = "static" ]; then
        read -rp "  IPv4 CIDR (e.g. 10.20.30.10/24): " v4_cidr
        read -rp "  IPv4 Gateway (optional, Enter to skip): " v4_gw
    fi

    read -rp "IPv6 mode [dhcp/static/disabled] (default: dhcp): " v6_mode
    v6_mode="${v6_mode:-dhcp}"
    local v6_cidr="" v6_gw=""
    if [ "$v6_mode" = "static" ]; then
        read -rp "  IPv6 CIDR (e.g. fd00:20:30::10/64): " v6_cidr
        read -rp "  IPv6 Gateway (optional, Enter to skip): " v6_gw
    fi

    if [ "$backend" = "nmcli" ]; then
        add_vlan_nmcli "$parent" "$vlan_id" "$v4_mode" "$v4_cidr" "$v4_gw" "$v6_mode" "$v6_cidr" "$v6_gw"
    else
        add_vlan_netplan "$parent" "$vlan_id" "$v4_mode" "$v4_cidr" "$v4_gw" "$v6_mode" "$v6_cidr" "$v6_gw"
    fi
}

remove_vlan_interactive() {
    require_root || return 1
    local backend
    backend="$(detect_backend)"
    read -rp "Parent NIC of VLAN to remove: " parent
    read -rp "VLAN ID to remove: " vlan_id
    if [ "$backend" = "nmcli" ]; then
        nmcli connection delete "bmas-vlan-${parent}.${vlan_id}"
        echo "[OK] Removed NetworkManager VLAN bmas-vlan-${parent}.${vlan_id}."
    elif [ "$backend" = "netplan" ]; then
        rm -f "/etc/netplan/90-bmas-vlan-${parent}-${vlan_id}.yaml"
        netplan apply
        echo "[OK] Removed Netplan VLAN ${parent}.${vlan_id}."
    else
        echo "[ERROR] Unsupported network backend." >&2
    fi
}

configure_bind_host() {
    echo "Current bind options:"
    echo "  ::          -> Dual-stack IPv6 + IPv4 across ALL NICs and VLANs (Recommended)"
    echo "  0.0.0.0     -> IPv4 only across all NICs and VLANs"
    echo "  <specific>  -> Pin to one management NIC/VLAN IPv4 or IPv6 address"
    read -rp "Enter BMAS_BIND_HOST (default ::): " bind_host
    bind_host="${bind_host:-::}"
    read -rp "Controller Port (default 5000): " ctrl_port
    ctrl_port="${ctrl_port:-5000}"
    read -rp "Engine Port (default 8000): " eng_port
    eng_port="${eng_port:-8000}"

    cat <<ENV_EOF > "$NET_ENV"
BMAS_BIND_HOST=${bind_host}
BMAS_CONTROLLER_PORT=${ctrl_port}
BMAS_ENGINE_PORT=${eng_port}
ENV_EOF
    echo "[OK] Saved bind configuration to $NET_ENV"
}

if [ "${1:-}" = "--status" ]; then
    show_status
    exit 0
fi

while true; do
    show_status
    echo "Select an option:"
    echo "  1) Add 802.1Q VLAN Interface (DHCPv4/DHCPv6 or Static IPv4/IPv6)"
    echo "  2) Remove BMAS-Managed VLAN Interface"
    echo "  3) Set Prometheus Bind Host (:: Dual-Stack / Specific NIC or VLAN IP)"
    echo "  4) Refresh Network Status"
    echo "  5) Exit"
    read -rp "Choice [1-5]: " choice
    case "$choice" in
        1) add_vlan_interactive ;;
        2) remove_vlan_interactive ;;
        3) configure_bind_host ;;
        4) ;;
        5) exit 0 ;;
        *) echo "[WARN] Invalid option." ;;
    esac
done
