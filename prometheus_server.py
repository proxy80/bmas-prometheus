#!/usr/bin/env python3
# ==============================================================================
# BARE METAL APPLIED SCIENCE LLC (BMAS) - CONFIDENTIAL & PROPRIETARY
# Project : BMAS Project Prometheus Server v1.2.0 (PKI/mTLS + Custom Ports + Multi-Arch)
# Copyright (c) 2026 Bare Metal Applied Science LLC. All Rights Reserved.
# ==============================================================================

import os
import argparse
import logging
import subprocess
from flask import Flask, jsonify, request

from prometheus_pkg.prometheus_core import (
    get_system_status,
    inspect_model_directory,
    sterilize_environment,
    launch_detached_coli,
    stage_remote_or_local_to_shm,
    save_pki_bundle,
    get_pki_status,
    verify_node_license,
    trim_ring_log,
)

app = Flask(__name__, static_folder=".", static_url_path="")

log = logging.getLogger("werkzeug")
log.setLevel(logging.ERROR)

CURRENT_ENGINE_PORT = int(os.environ.get("BMAS_ENGINE_PORT", "8000"))
CONTROLLER_PORT = int(os.environ.get("BMAS_CONTROLLER_PORT", "5000"))


def _require_license():
    lic = verify_node_license()
    return lic.get("licensed", False), lic


@app.route("/")
def serve_dashboard():
    return app.send_static_file("index.html")



_PREV_CPU = [0, 0]

def _get_live_silicon_load():
    """Lightweight real-time CPU % (/proc/stat) + GPU %/VRAM/Temp (nvidia-smi)."""
    cpu_pct = 0.0
    try:
        with open("/proc/stat", "r") as f:
            parts = [int(x) for x in f.readline().split()[1:8]]
        idle = parts[3] + parts[4]
        total = sum(parts)
        dt = total - _PREV_CPU[0]
        di = idle - _PREV_CPU[1]
        if _PREV_CPU[0] > 0 and dt > 0:
            cpu_pct = round(max(0.0, min(100.0, (1.0 - (di / dt)) * 100.0)), 1)
        _PREV_CPU[0], _PREV_CPU[1] = total, idle
    except Exception:
        pass

    gpu_pct, vram_used, vram_total, gpu_temp = 0.0, 0, 0, 0
    try:
        out = subprocess.check_output(
            ["nvidia-smi", "--query-gpu=utilization.gpu,memory.used,memory.total,temperature.gpu",
             "--format=csv,noheader,nounits"],
            stderr=subprocess.DEVNULL, timeout=1.5
        ).decode().strip().splitlines()[0]
        g, vu, vt, gt = [x.strip() for x in out.split(",")]
        gpu_pct = float(g)
        vram_used = int(float(vu))
        vram_total = int(float(vt))
        gpu_temp = int(float(gt))
    except Exception:
        pass

    return {
        "cpu_pct": cpu_pct,
        "gpu_pct": gpu_pct,
        "peak_pct": round(max(cpu_pct, gpu_pct), 1),
        "vram_used_mb": vram_used,
        "vram_total_mb": vram_total,
        "gpu_temp_c": gpu_temp,
    }

@app.route("/api/status", methods=["GET"])
def api_status():
    global CURRENT_ENGINE_PORT
    req_port = request.args.get("engine_port", type=int)
    if req_port and 1024 <= req_port <= 65535:
        CURRENT_ENGINE_PORT = req_port
    status = get_system_status(CURRENT_ENGINE_PORT)
    status["controller_port"] = CONTROLLER_PORT
    status["live_load"] = _get_live_silicon_load()
    return jsonify(status)


@app.route("/api/config/ports", methods=["POST"])
def set_engine_port():
    global CURRENT_ENGINE_PORT
    data = request.json or {}
    new_port = int(data.get("engine_port", CURRENT_ENGINE_PORT))
    if not (1024 <= new_port <= 65535):
        return jsonify({"error": "Port must be between 1024 and 65535"}), 400
    CURRENT_ENGINE_PORT = new_port
    return jsonify({"status": f"Target Engine Port updated to :{CURRENT_ENGINE_PORT}", "engine_port": CURRENT_ENGINE_PORT})


@app.route("/api/pki/status", methods=["GET"])
def api_pki_status():
    return jsonify(get_pki_status())


@app.route("/api/pki/save", methods=["POST"])
def api_pki_save():
    ok, _ = _require_license()
    if not ok:
        return jsonify({"error": "Commercial License Required ($499)"}), 403
    data = request.json or {}
    res = save_pki_bundle(
        ca_pem=data.get("ca_pem", ""),
        client_key=data.get("client_key", ""),
        cert_types=data.get("cert_types", []),
        endpoint_url=data.get("endpoint_url", ""),
    )
    return jsonify(res)


@app.route("/api/license/activate", methods=["POST"])
def activate_license():
    data = request.json or {}
    key = data.get("license_key", "").strip()
    if not key.startswith("PROM-"):
        return jsonify({"error": "Invalid key format. Must begin with PROM-"}), 400

    bmas_home = os.environ.get("PROMETHEUS_HOME") or os.environ.get("BMAS_HOME") or os.path.dirname(os.path.abspath(__file__))
    lic_path = os.path.join(bmas_home, "prometheus.lic")
    with open(lic_path, "w") as f:
        f.write(key + "\n")

    lic = verify_node_license(lic_path)
    if not lic.get("licensed"):
        return jsonify({"error": f"License validation failed: {lic.get('tier')}"}), 403

    return jsonify({"status": f"Node Activated: {lic.get('tier')} ({lic.get('days_remaining')} days remaining)", "license": lic})


@app.route("/api/io_metrics", methods=["GET"])
def get_io_metrics():
    try:
        with open("/proc/diskstats", "r") as f:
            lines = f.readlines()
        total_sectors_read = 0
        total_sectors_written = 0
        for line in lines:
            parts = line.split()
            if len(parts) >= 13:
                if parts[2].startswith("loop") or parts[2].startswith("ram"):
                    continue
                total_sectors_read += int(parts[5])
                total_sectors_written += int(parts[9])
        return jsonify({
            "bytes_read": total_sectors_read * 512,
            "bytes_written": total_sectors_written * 512,
        })
    except Exception:
        return jsonify({"bytes_read": 0, "bytes_written": 0})


@app.route("/api/kill", methods=["POST"])
def kill_process():
    ok, _ = _require_license()
    if not ok:
        return jsonify({"error": "Commercial License Required ($499)"}), 403
    data = request.json or {}
    pid = str(data.get("pid", "")).strip()
    if pid.isdigit():
        subprocess.run(["kill", "-9", pid], check=False)
        return jsonify({"status": f"SIGKILL deployed to PID {pid}"})
    return jsonify({"error": "Invalid PID"}), 400


@app.route("/api/scan", methods=["POST"])
def scan_source():
    data = request.json or {}
    path = data.get("path", "").strip()
    if not path:
        return jsonify({"error": "Please enter a Local or NFS directory path to scan."}), 400
    if not os.path.exists(path):
        return jsonify({"error": f"Local/NFS path not found or not mounted: {path}"}), 400

    status_snapshot = get_system_status(CURRENT_ENGINE_PORT)
    shm_total_gb = status_snapshot.get("shm_total_gb", 15.6)

    models = []
    for item in sorted(os.listdir(path)):
        full_path = os.path.join(path, item)
        if os.path.isdir(full_path) and not item.startswith("."):
            meta = inspect_model_directory(full_path, shm_total_gb)
            models.append(meta)
    return jsonify({"models": models, "shm_total_gb": shm_total_gb})


@app.route("/api/io_stream", methods=["GET"])
def io_stream():
    try:
        pids = subprocess.check_output(
            ["pgrep", "-f", "cp -r|aws s3|s5cmd|hf download|wget|azcopy|gsutil"], stderr=subprocess.DEVNULL
        ).decode().strip().splitlines()
        active_pids = [p for p in pids if p]
        if active_pids:
            pid = active_pids[0]
            try:
                size = subprocess.check_output(["du", "-sh", "/dev/shm/colibri_models"], stderr=subprocess.DEVNULL).decode().split()[0]
            except Exception:
                size = "0B"
            return jsonify({"active": True, "pid": pid, "size": size})
    except Exception:
        pass
    return jsonify({"active": False})


@app.route("/api/sterilize", methods=["POST"])
def api_sterilize():
    ok, _ = _require_license()
    if not ok:
        return jsonify({"error": "Commercial License Required"}), 403
    return jsonify(sterilize_environment(wipe_shm=True, engine_port=CURRENT_ENGINE_PORT))


@app.route("/api/stop", methods=["POST"])
def api_stop():
    ok, _ = _require_license()
    if not ok:
        return jsonify({"error": "Commercial License Required"}), 403
    return jsonify(sterilize_environment(wipe_shm=False, engine_port=CURRENT_ENGINE_PORT))


@app.route("/api/load", methods=["POST"])
def load_to_ram():
    ok, _ = _require_license()
    if not ok:
        return jsonify({"error": "Commercial License Required ($499)"}), 403

    data = request.json or {}
    source_path = data.get("source_path", "").strip()
    protocol = data.get("protocol", "local").strip().lower()
    target_name = data.get("target_name", "").strip()
    s3_endpoint = data.get("s3_endpoint", "").strip()

    if protocol in ("local", "nfs") and not source_path.startswith(("s3://", "http://", "https://", "hf://", "gs://")):
        if not os.path.exists(source_path):
            return jsonify({"error": f"Source path not found: {source_path}"}), 400
        status_snapshot = get_system_status(CURRENT_ENGINE_PORT)
        shm_total_gb = status_snapshot.get("shm_total_gb", 15.6)
        meta = inspect_model_directory(source_path, shm_total_gb)
        if not meta.get("fits_shm", True):
            return jsonify({
                "error": f"Model ({meta.get('size')}) exceeds /dev/shm capacity ({shm_total_gb}GB). Use 'Direct Run' or expand /dev/shm."
            }), 400

    res = stage_remote_or_local_to_shm(source_path, protocol=protocol, target_name=target_name, s3_endpoint=s3_endpoint)
    if "error" in res:
        return jsonify(res), 400
    return jsonify(res)


@app.route("/api/launch", methods=["POST"])
def launch_engine():
    ok, _ = _require_license()
    if not ok:
        return jsonify({"error": "Commercial License Required ($499)"}), 403

    data = request.json or {}
    model_name = data.get("model_name", "").strip()
    target_path = f"/dev/shm/colibri_models/{model_name}"
    meta = inspect_model_directory(target_path)
    if not meta.get("ready_for_coli", True):
        return jsonify({"error": f"Cannot boot {model_name} in Colibrì: {meta.get('hint')}"}), 400

    res = launch_detached_coli(target_path, mode_label="RAM Mapped /dev/shm", engine_port=CURRENT_ENGINE_PORT)
    if "error" in res:
        return jsonify(res), 400
    return jsonify(res)


@app.route("/api/launch_direct", methods=["POST"])
def launch_direct():
    ok, _ = _require_license()
    if not ok:
        return jsonify({"error": "Commercial License Required ($499)"}), 403

    data = request.json or {}
    target_path = data.get("target_path", "").strip()
    meta = inspect_model_directory(target_path)
    if not meta.get("ready_for_coli", True):
        return jsonify({"error": f"Format Incompatible with Colibrì: {meta.get('hint')}"}), 400

    res = launch_detached_coli(target_path, mode_label="Direct NVMe/NFS mmap Stream", engine_port=CURRENT_ENGINE_PORT)
    if "error" in res:
        return jsonify(res), 400
    return jsonify(res)


@app.route("/api/logs", methods=["GET"])
def get_logs():
    log_path = "/tmp/colibri.log"
    if not os.path.exists(log_path):
        return jsonify({"logs": "Waiting for engine telemetry..."})
    try:
        trim_ring_log()
        logs = subprocess.check_output(["tail", "-n", "45", log_path], stderr=subprocess.DEVNULL).decode(errors="replace")
        return jsonify({"logs": logs})
    except Exception:
        return jsonify({"logs": "Log read error."})



@app.route("/api/network/interfaces", methods=["GET"])
def get_network_interfaces():
    """Return multi-homed NICs, 802.1Q VLANs, and IPv4/IPv6 addresses."""
    import json as _json
    interfaces = []
    try:
        raw = subprocess.check_output(["ip", "-j", "-d", "addr", "show"], text=True, timeout=5)
        for item in _json.loads(raw):
            ifname = item.get("ifname", "")
            if ifname == "lo":
                continue
            linkinfo = item.get("linkinfo", {}) or {}
            info_data = linkinfo.get("info_data", {}) or {}
            vlan_id = info_data.get("id") if linkinfo.get("info_kind") == "vlan" else None
            addrs = []
            for a in item.get("addr_info", []):
                if a.get("family") in ("inet", "inet6"):
                    addrs.append({
                        "family": a.get("family"),
                        "address": a.get("local"),
                        "prefixlen": a.get("prefixlen"),
                        "scope": a.get("scope"),
                        "dynamic": bool(a.get("dynamic", False)),
                    })
            interfaces.append({
                "ifname": ifname,
                "state": item.get("operstate", "UNKNOWN"),
                "vlan_id": vlan_id,
                "parent": item.get("link"),
                "addresses": addrs,
            })
    except Exception as exc:
        return jsonify({"error": str(exc), "interfaces": []}), 500
    return jsonify({
        "bind_host": os.environ.get("BMAS_BIND_HOST", os.environ.get("BMAS_HOST", "::")),
        "controller_port": CONTROLLER_PORT,
        "engine_port": CURRENT_ENGINE_PORT,
        "interfaces": interfaces,
    })

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="BMAS Project Prometheus Server")
    parser.add_argument("--host", default=os.environ.get("BMAS_BIND_HOST", os.environ.get("BMAS_HOST", "::")), help="Controller bind host (default: :: dual-stack all NICs/VLANs)")
    parser.add_argument("--port", type=int, default=int(os.environ.get("BMAS_CONTROLLER_PORT", "5000")), help="Web Controller TCP port (default: 5000)")
    parser.add_argument("--engine-port", type=int, default=int(os.environ.get("BMAS_ENGINE_PORT", "8000")), help="Inference Engine TCP port (default: 8000)")
    args = parser.parse_args()

    CONTROLLER_PORT = args.port
    CURRENT_ENGINE_PORT = args.engine_port

    display_host = f"[{args.host}]" if ":" in args.host and not args.host.startswith("[") else args.host
    print(f"[BMAS-PROMETHEUS] Starting C-Extension Controller v1.2.0 on http://{display_host}:{CONTROLLER_PORT} (Engine Port :{CURRENT_ENGINE_PORT})")
    app.run(host=args.host, port=CONTROLLER_PORT, threaded=True)
