#!/usr/bin/env python3
from gguf_preflight import validate_gguf_for_prometheus, RULESET_VERSION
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
from gpu_workers import gpu_bp
app.register_blueprint(gpu_bp)

def _bmas_partition_spawn(cmd, **kwargs):
    """Wrap subprocess.Popen to pin CUDA_VISIBLE_DEVICES, partition port, split-mode, and Prism binary."""
    env = dict(kwargs.pop("env", None) or os.environ)
    cmd = list(cmd)
    try:
        data = request.get_json(silent=True) or {}
    except RuntimeError:
        data = {}

    gpu_ids = str(data.get("cuda_visible_devices") or data.get("gpu_ids") or "").strip()
    if gpu_ids:
        env["CUDA_VISIBLE_DEVICES"] = gpu_ids

    req_port = data.get("port")
    pub_port = 8000
    if "--port" in cmd:
        idx = cmd.index("--port")
        if idx + 1 < len(cmd):
            try:
                pub_port = int(req_port or cmd[idx + 1])
            except Exception:
                pub_port = 8000
            if pub_port in (8085, 5000):
                pub_port = 8000
            backend_port = pub_port + 10000 if pub_port < 10000 else pub_port
            cmd[idx + 1] = str(backend_port)
    if "--host" in cmd:
        h_idx = cmd.index("--host")
        if h_idx + 1 < len(cmd):
            cmd[h_idx + 1] = "127.0.0.1"

    engine = str(data.get("engine") or "").strip()
    if engine.startswith("prism") and "_find_prism_llama_server" in globals():
        prism_bin = _find_prism_llama_server()
        if prism_bin:
            cmd[0] = prism_bin

    split_mode = str(data.get("split_mode") or "").strip()
    if "," in gpu_ids and split_mode in ("layer", "row") and "--split-mode" not in cmd:
        cmd.extend(["--split-mode", split_mode])

    api_key = str(data.get("api_key") or "").strip()
    if api_key and "--api-key" not in cmd:
        cmd.extend(["--api-key", api_key])

    part_name = data.get("partition_name") or f"solo-gpu-{gpu_ids or '0'}"
    try:
        with open("/tmp/colibri.log", "a") as _lf:
            _lf.write(f"[BMAS-PARTITION] {part_name} | CUDA_VISIBLE_DEVICES={env.get('CUDA_VISIBLE_DEVICES', 'all')} | CMD={' '.join(['***' if i > 0 and cmd[i-1] == '--api-key' else c for i, c in enumerate(cmd)])}\n")
    except Exception:
        pass

    proc = subprocess.Popen(cmd, env=env, **kwargs)

    # Auto-ensure Smart Proxy (:8085) is live and synced to the spawned GPU without flipping Kill Switch
    def _bmas_sync_smart_proxy(_gpu_str, _part_name, _pub_port=8000):
        import json as _json, time as _time, urllib.request as _ur
        try:
            primary_gpu = int(str(_gpu_str).split(",")[0].strip()) if _gpu_str else 0
        except Exception:
            primary_gpu = 0
        proxy_base = "http://127.0.0.1:8085"
        status_data = None
        try:
            with _ur.urlopen(f"{proxy_base}/api/proxy/status", timeout=0.8) as r:
                status_data = _json.loads(r.read().decode("utf-8"))
        except Exception:
            try:
                proxy_py = os.path.join(os.path.dirname(os.path.abspath(__file__)), "prometheus_proxy.py")
                py_bin = sys.executable
                with open("/tmp/prometheus_proxy.log", "a") as _plog:
                    subprocess.Popen(
                        [py_bin, proxy_py, "--host", "0.0.0.0", "--port", "8085"],
                        stdout=_plog, stderr=_plog, start_new_session=True
                    )
                for _ in range(10):
                    _time.sleep(0.25)
                    try:
                        with _ur.urlopen(f"{proxy_base}/api/proxy/status", timeout=0.8) as r:
                            status_data = _json.loads(r.read().decode("utf-8"))
                            break
                    except Exception:
                        pass
            except Exception:
                pass
        if status_data is not None:
            try:
                payload = _json.dumps({
                    "enabled": bool(status_data.get("enabled", True)),
                    "selected_gpu": primary_gpu
                }).encode("utf-8")
                req = _ur.Request(
                    f"{proxy_base}/api/proxy/toggle",
                    data=payload,
                    headers={"Content-Type": "application/json"},
                    method="POST"
                )
                with _ur.urlopen(req, timeout=1.5):
                    pass
                bind_payload = _json.dumps({
                    "public_port": int(_pub_port),
                    "backend_port": int(_pub_port) + 10000 if int(_pub_port) < 10000 else int(_pub_port),
                    "gpu": primary_gpu
                }).encode("utf-8")
                breq = _ur.Request(
                    f"{proxy_base}/api/proxy/bind",
                    data=bind_payload,
                    headers={"Content-Type": "application/json"},
                    method="POST"
                )
                with _ur.urlopen(breq, timeout=1.5):
                    pass
                with open("/tmp/colibri.log", "a") as _lf:
                    _lf.write(f"[BMAS-SMART-PROXY] Auto-routed {_part_name} (GPU {primary_gpu}) -> :8085 (enabled={status_data.get('enabled', True)})\n")
            except Exception:
                pass

    import threading as _bmas_th
    _bmas_th.Thread(target=_bmas_sync_smart_proxy, args=(gpu_ids, part_name, pub_port), daemon=True).start()
    return proc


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

def _get_shm_metrics():
    try:
        st = os.statvfs("/dev/shm")
        total = int(st.f_frsize * st.f_blocks)
        avail = int(st.f_frsize * st.f_bavail)
        used = max(0, total - avail)
        pct = round((used / total) * 100, 1) if total > 0 else 0.0
        return {
            "shm_total_bytes": total,
            "shm_used_bytes": used,
            "shm_avail_bytes": avail,
            "shm_percent": pct,
        }
    except Exception:
        return {
            "shm_total_bytes": 0,
            "shm_used_bytes": 0,
            "shm_avail_bytes": 0,
            "shm_percent": 0.0,
        }

def _get_all_gpus():
    """Return telemetry for all detected NVIDIA GPUs (up to 8) via nvidia-smi."""
    gpus = []
    try:
        out = subprocess.check_output(
            [
                "nvidia-smi",
                "--query-gpu=index,name,utilization.gpu,memory.used,memory.total,temperature.gpu",
                "--format=csv,noheader,nounits",
            ],
            stderr=subprocess.DEVNULL,
            timeout=2,
        ).decode("utf-8", errors="ignore").strip()
        for line in out.splitlines()[:8]:
            parts = [p.strip() for p in line.split(",")]
            if len(parts) >= 6:
                gpus.append({
                    "index": int(parts[0]),
                    "name": parts[1],
                    "util_pct": int(float(parts[2])) if parts[2].replace(".", "", 1).isdigit() else 0,
                    "vram_used_mib": int(float(parts[3])) if parts[3].replace(".", "", 1).isdigit() else 0,
                    "vram_total_mib": int(float(parts[4])) if parts[4].replace(".", "", 1).isdigit() else 0,
                    "temp_c": int(float(parts[5])) if parts[5].replace(".", "", 1).isdigit() else 0,
                })
    except Exception:
        pass
    return gpus


@app.route("/api/gpus", methods=["GET"])
def api_gpus():
    try:
        from gpu_telemetry import collect_per_gpu_telemetry
        data = collect_per_gpu_telemetry()
        for g in data.get("gpus", []):
            g["util_pct"] = g.get("gpu_util_pct", 0)
        return jsonify(data)
    except Exception:
        return jsonify({"gpus": _get_all_gpus()})

# --- BMAS KV-Cache Governor (Deterministic Smart Reset + OOM Guardrail) ---
_KV_GOV_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), ".kv_governor.json")

def _load_kv_gov():
    import json
    default_ctx = int(os.environ.get("BMAS_CTX_SIZE", "16384"))
    state = {"ctx_size": default_ctx, "kv_quant": "f16"}
    try:
        if os.path.exists(_KV_GOV_FILE):
            with open(_KV_GOV_FILE, "r", encoding="utf-8") as f:
                data = json.load(f)
            if isinstance(data.get("ctx_size"), int) and data["ctx_size"] >= 2048:
                state["ctx_size"] = data["ctx_size"]
            if data.get("kv_quant") in ("f16", "q8_0", "q4_0"):
                state["kv_quant"] = data["kv_quant"]
    except Exception:
        pass
    return state

def _save_kv_gov(ctx_size, kv_quant):
    import json
    state = {"ctx_size": int(ctx_size), "kv_quant": kv_quant if kv_quant in ("f16", "q8_0", "q4_0") else "f16"}
    with open(_KV_GOV_FILE, "w", encoding="utf-8") as f:
        json.dump(state, f)
    return state

def _get_free_vram_mib():
    try:
        out = subprocess.check_output(
            ["nvidia-smi", "--query-gpu=memory.free", "--format=csv,noheader,nounits"],
            stderr=subprocess.DEVNULL,
        ).decode().strip().splitlines()
        vals = [int(x.strip()) for x in out if x.strip().isdigit()]
        vis = os.environ.get("CUDA_VISIBLE_DEVICES", "").strip()
        if vis and vis.lower() != "all":
            idxs = [int(i) for i in vis.split(",") if i.strip().isdigit()]
            vals = [vals[i] for i in idxs if 0 <= i < len(vals)]
        return sum(vals)
    except Exception:
        return 0

def _kv_engine_args(model_file=None):
    st = _load_kv_gov()
    ctx = int(st.get("ctx_size", 4096))
    kvq = st.get("kv_quant", "q8_0")

    # Smart VRAM headroom guard: step down KV cache before spilling out of GDDR6
    if model_file and os.path.exists(model_file):
        free_mib = _get_free_vram_mib()
        model_mib = os.path.getsize(model_file) / (1024 * 1024)
        headroom_mib = free_mib - model_mib
        if free_mib > 0 and headroom_mib > 400:
            if headroom_mib < 1500:
                if kvq == "f16":
                    kvq = "q8_0"
                    ctx = min(ctx, 4096)
                else:
                    ctx = min(ctx, 8192)
            elif headroom_mib < 2800:
                ctx = min(ctx, 8192)
                if kvq == "f16":
                    kvq = "q8_0"

    args = ["-c", str(ctx), "-np", "1", "-fa", "on"]
    if ctx > 262144:
        args.extend(["--rope-scaling", "yarn", "--rope-scale", str(max(2, ctx // 262144))])
    if kvq in ("q8_0", "q4_0"):
        args.extend(["-ctk", kvq, "-ctv", kvq])
    elif "qwen4" in str(model_file).lower():
        args.extend(["-ctk", "q8_0", "-ctv", "q8_0"])
    try:
        tst = _bmas_load_threads_state()
        if tst.get("enabled"):
            args.extend(["-t", str(tst["safe_t"])])
    except Exception:
        pass
    return args

def _inspect_running_llama():
    """Inspect active llama-server / llama-server-prism process without touching /dev/shm."""
    try:
        out = subprocess.check_output(["ps", "-eo", "pid,args"], stderr=subprocess.DEVNULL).decode("utf-8", errors="ignore")
        for line in out.splitlines():
            if "llama-server" in line and "grep" not in line:
                parts = line.strip().split(None, 1)
                if len(parts) < 2:
                    continue
                pid = int(parts[0])
                cmd = parts[1]
                tokens = cmd.split()
                binary = tokens[0]
                model_path = None
                active_ctx = None
                for idx, tok in enumerate(tokens):
                    if tok == "-m" and idx + 1 < len(tokens):
                        model_path = tokens[idx + 1]
                    elif tok in ("-c", "--ctx-size") and idx + 1 < len(tokens):
                        try:
                            active_ctx = int(tokens[idx + 1])
                        except Exception:
                            pass
                model_mib = 0
                if model_path and os.path.exists(model_path):
                    model_mib = int(os.path.getsize(model_path) / (1024 * 1024))
                return {
                    "running": True,
                    "pid": pid,
                    "binary": binary,
                    "model_path": model_path,
                    "model_name": os.path.basename(model_path) if model_path else None,
                    "model_mib": model_mib,
                    "active_ctx": active_ctx,
                }
    except Exception:
        pass
    return {"running": False, "pid": None, "binary": None, "model_path": None, "model_name": None, "model_mib": 0, "active_ctx": None}

def _wait_port_free(port, timeout_s=6.0):
    import socket, time
    deadline = time.time() + timeout_s
    while time.time() < deadline:
        busy = False
        for fam, addr in ((socket.AF_INET6, "::1"), (socket.AF_INET, "127.0.0.1")):
            try:
                with socket.socket(fam, socket.SOCK_STREAM) as s:
                    s.settimeout(0.25)
                    if s.connect_ex((addr, int(port))) == 0:
                        busy = True
                        break
            except Exception:
                pass
        if not busy:
            return True
        time.sleep(0.25)
    return False

@app.route("/api/kv_governor", methods=["GET", "POST"])
def api_kv_governor():
    import signal, time
    if request.method == "GET":
        gpus = _get_all_gpus()
        total_vram_mib = sum(g.get("vram_total_mib", 0) for g in gpus)
        used_vram_mib = sum(g.get("vram_used_mib", 0) for g in gpus)
        st = _load_kv_gov()
        proc = _inspect_running_llama()
        return jsonify({
            "ctx_size": st["ctx_size"],
            "kv_quant": st["kv_quant"],
            "gpu_count": len(gpus),
            "total_vram_mib": total_vram_mib,
            "used_vram_mib": used_vram_mib,
            "engine": proc,
            "port": CURRENT_ENGINE_PORT,
        })

    try:
        data = request.get_json(silent=True) or {}
        ctx_size = int(data.get("ctx_size", 16384))
        kv_quant = str(data.get("kv_quant", "f16")).lower()
        reload_now = bool(data.get("reload_now", True))
        st = _save_kv_gov(ctx_size, kv_quant)

        proc = _inspect_running_llama()
        reloaded = False
        msg = f"Saved KV-Cache Governor: {ctx_size} tokens ({kv_quant.upper()})."

        if reload_now and proc.get("running") and proc.get("binary") and proc.get("model_path"):
            try:
                os.kill(proc["pid"], signal.SIGTERM)
            except Exception:
                pass
            if not _wait_port_free(CURRENT_ENGINE_PORT, timeout_s=5.0):
                try:
                    os.kill(proc["pid"], signal.SIGKILL)
                except Exception:
                    pass
                _wait_port_free(CURRENT_ENGINE_PORT, timeout_s=3.0)
            time.sleep(0.4)
            _bmas_partition_spawn(
                [proc["binary"], "-m", proc["model_path"], "--host", "::", "--port", str(CURRENT_ENGINE_PORT), *_auto_ngl_args(proc["model_path"]), *_kv_engine_args(proc["model_path"])],
                stdout=open("/tmp/colibri.log", "a"),
                stderr=subprocess.STDOUT,
            )
            reloaded = True
            msg = f"Smart Reset complete: relaunched {proc['model_name']} on :{CURRENT_ENGINE_PORT} at {ctx_size} tokens ({kv_quant.upper()})."

        return jsonify({"ok": True, "reloaded": reloaded, "message": msg, "state": st})
    except Exception as e:
        return jsonify({"ok": False, "message": f"Smart Reset error: {e}"}), 500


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
            meta = _enrich_model_autofix(meta, path)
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
    if not meta.get("ready_for_coli", True) and not _glob.glob(os.path.join(target_path, "*.gguf")):
        return jsonify({"error": f"Cannot boot {model_name} in Colibrì: {meta.get('hint')}"}), 400

    ggufs_in_ram = sorted(f for f in _glob.glob(os.path.join(target_path, "*.gguf")) if "mmproj" not in os.path.basename(f).lower())
    if ggufs_in_ram:
        llama_bin = _find_prism_llama_server() if _is_ptq1_dir(target_path if "target_path" in locals() else model_dir) else _find_llama_server()
        if not llama_bin:
            return jsonify({"error": "llama-server not installed."}), 400
        _bmas_partition_spawn(
            [llama_bin, "--metrics", "-m", ggufs_in_ram[0], "--host", "::", "--port", str(CURRENT_ENGINE_PORT), *_auto_ngl_args(ggufs_in_ram[0]), *_kv_engine_args(ggufs_in_ram[0])],
            stdout=open("/tmp/colibri.log", "a"),
            stderr=subprocess.STDOUT,
        )
        res = {"status": f"Booted GGUF from RAM (/dev/shm): {os.path.basename(ggufs_in_ram[0])} on :{CURRENT_ENGINE_PORT}"}
    else:
        _ggufs_ram = sorted(_glob.glob(os.path.join(target_path, '*.gguf')))
        if _ggufs_ram:
            _is_ptq = _is_ptq1_dir(target_path)
            _lbin = _find_prism_llama_server() if _is_ptq else _find_llama_server()
            if not _lbin:
                return jsonify({'error': 'GGUF runtime not installed. Click Fix & Rescan first.'}), 400
            _bmas_partition_spawn(
                [_lbin, '-m', _ggufs_ram[0], '--host', '::', '--port', str(CURRENT_ENGINE_PORT), *_auto_ngl_args(_ggufs_ram[0]), *_kv_engine_args(_ggufs_ram[0])],
                stdout=open('/tmp/colibri.log', 'a'),
                stderr=subprocess.STDOUT,
            )
            res = {'status': f'Booted GGUF via {os.path.basename(_lbin)}: {os.path.basename(_ggufs_ram[0])} on :{CURRENT_ENGINE_PORT}'}
        else:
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
    if not meta.get("ready_for_coli", True) and not _glob.glob(os.path.join(target_path, "*.gguf")):
        return jsonify({"error": f"Format Incompatible with Colibrì: {meta.get('hint')}"}), 400

    _ggufs_ram = sorted(_glob.glob(os.path.join(target_path, '*.gguf')))
    if _ggufs_ram:
        _is_ptq = _is_ptq1_dir(target_path)
        _lbin = _find_prism_llama_server() if _is_ptq else _find_llama_server()
        if not _lbin:
            return jsonify({'error': 'GGUF runtime not installed. Click Fix & Rescan first.'}), 400
        _bmas_partition_spawn(
            [_lbin, '-m', _ggufs_ram[0], '--host', '::', '--port', str(CURRENT_ENGINE_PORT), *_auto_ngl_args(_ggufs_ram[0]), *_kv_engine_args(_ggufs_ram[0])],
            stdout=open('/tmp/colibri.log', 'a'),
            stderr=subprocess.STDOUT,
        )
        res = {'status': f'Booted GGUF via {os.path.basename(_lbin)}: {os.path.basename(_ggufs_ram[0])} on :{CURRENT_ENGINE_PORT}'}
    else:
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

# ==============================================================================
# BMAS AUTO-FIX WIZARD & GGUF RUNTIME BRIDGE
# ==============================================================================
import shutil as _shutil
import glob as _glob

_AUTOFIX_STATE = {"running": False, "status": "idle", "message": "", "pid": None}

def _find_prism_llama_server():
    candidates = [
        os.path.join(os.path.dirname(os.path.abspath(__file__)), "bin", "llama-server-prism"),
        "/opt/bmas-prometheus/bin/llama-server-prism",
    ]
    for c in candidates:
        if c and os.path.isfile(c) and os.access(c, os.X_OK):
            return c
    return None

def _is_ptq1_dir(model_dir):
    return any("ptq1_0" in os.path.basename(f).lower() for f in _glob.glob(os.path.join(model_dir, "*.gguf")))

def _auto_ngl_args(model_file):
    """Return GPU offload & architecture-specific flags (including Auto-Qwen4 Engram + MTP)."""
    is_qwen4 = "qwen4" in str(model_file).lower()
    try:
        free_mib = _get_free_vram_mib()
        model_mib = os.path.getsize(model_file) / (1024 * 1024)
    except Exception:
        free_mib, model_mib = 0, 0

    mmproj_args = []
    try:
        _mdir = os.path.dirname(os.path.abspath(str(model_file)))
        _mmprojs = sorted(_glob.glob(os.path.join(_mdir, "*mmproj*.gguf")))
        if _mmprojs:
            mmproj_args = ["--mmproj", _mmprojs[0]]
    except Exception:
        pass

    if is_qwen4:
        args = [
            "--load-mode", "mmap",
            "--lazy-mode", "on",
            "--jinja",
            "-ngl", "99",
            "--spec-type", "draft-mtp",
            "--spec-draft-n-max", "1",
            "--temp", "1.0",
            "--top-p", "0.95",
            "--top-k", "20",
            "--min-p", "0.0",
        ]
        # Lazy-load Engram from NVMe; offload routed MoE experts to RAM if GPU VRAM < model + headroom
        if free_mib > 0 and (model_mib + 4096 < free_mib):
            args.extend(["-ot", "per_layer_token_embd=CPU"])
        else:
            args.extend(["-ot", "per_layer_token_embd=CPU,.ffn_.*_exps.=CPU"])
        return args + mmproj_args

    if free_mib > 0 and (model_mib + 512 < free_mib):
        return ["-ngl", "99"] + mmproj_args
    return mmproj_args

def _llama_server_build_num(bin_path):
    """Parse build number from llama-server --version (returns int or 0)."""
    try:
        out = subprocess.check_output([bin_path, "--version"], stderr=subprocess.STDOUT, timeout=5).decode("utf-8", errors="ignore")
        m = re.search(r"(?:build\s+|version:\s*b?)(\d{4,6})", out, re.I)
        return int(m.group(1)) if m else 0
    except Exception:
        return 0

def _find_llama_server():
    candidates = [
        os.path.join(os.path.dirname(os.path.abspath(__file__)), "bin", "llama-server"),
        "/opt/bmas-prometheus/bin/llama-server",
        os.path.expanduser("~/llama.cpp/build/bin/llama-server"),
        _shutil.which("llama-server") or "",
    ]
    for c in candidates:
        if c and os.path.isfile(c) and os.access(c, os.X_OK):
            return c
    return None

def _enrich_model_autofix(meta, parent_dir):
    badge = str(meta.get("badge", "")).upper()
    meta["runtime"] = "colibri"
    meta["fixable"] = False
    meta["fix_type"] = ""
    meta["fix_reason"] = ""

    if "GGUF" in badge:
        model_dir = meta.get("path", "")
        gguf_files = sorted(
            os.path.join(model_dir, f)
            for f in (os.listdir(model_dir) if os.path.isdir(model_dir) else [])
            if f.lower().endswith(".gguf")
        )
        preflight = validate_gguf_for_prometheus(gguf_files[0]) if gguf_files else None
        meta["preflight_ruleset"] = RULESET_VERSION
        if preflight and not preflight["compatible"]:
            meta["badge"] = "INCOMPATIBLE GGUF"
            meta["badge_color"] = "danger"
            meta["ready_for_coli"] = False
            meta["fixable"] = False
            meta["runtime"] = "blocked"
            meta["hint"] = preflight["reason"]
            meta["fix_reason"] = preflight["reason"]
            return meta

        needs_prism = False if (preflight and preflight.get("engine") == "llama-server") else _is_ptq1_dir(model_dir)
        llama_bin = _find_prism_llama_server() if needs_prism else _find_llama_server()
        if llama_bin:
            meta["badge"] = "PTQ1 READY" if needs_prism else "GGUF READY"
            meta["badge_color"] = "success"
            meta["ready_for_coli"] = True
            meta["runtime"] = "llama.cpp"
            pf_note = f" | {preflight['reason']}" if preflight else ""
            meta["hint"] = f"GGUF runtime ready ({llama_bin}){pf_note}. Click Load to RAM or Direct Run."
        else:
            meta["ready_for_coli"] = False
            meta["fixable"] = True
            if needs_prism:
                meta["badge"] = "NEEDS PRISM FORK"
                meta["badge_color"] = "warning"
                meta["fix_type"] = "install_prism_llama_cpp"
                meta["fix_reason"] = (
                    "PTQ1_0 ternary weights require PrismML's llama.cpp fork (upstream llama-server cannot load PTQ1_0). "
                    "Prometheus can build llama-server-prism with CUDA support into ./bin/llama-server-prism and automatically rescan."
                )
            else:
                meta["fix_type"] = "install_llama_cpp"
                meta["fix_reason"] = (
                    "GGUF runtime (llama-server) is not installed. "
                    "Prometheus can build llama-server with CUDA support into ./bin/llama-server and automatically rescan."
                )
    elif "QUANT" in badge:
        meta["fixable"] = True
        meta["fix_type"] = "quant_convert_info"
        siblings = [
            d for d in os.listdir(parent_dir)
            if os.path.isdir(os.path.join(parent_dir, d)) and ("i4" in d.lower() or "i8" in d.lower())
        ]
        sib_note = f" Already-converted Colibri models found: {', '.join(siblings)}." if siblings else ""
        meta["fix_reason"] = (
            "Raw Hugging Face weights must be quantized to Colibri INT4/INT8 format before Direct Run." + sib_note
        )
    return meta


@app.route("/api/model/autofix", methods=["POST"])
def api_model_autofix():
    data = request.json or {}
    fix_type = data.get("fix_type", "").strip()

    if fix_type == "install_prism_llama_cpp":
        if _AUTOFIX_STATE["running"]:
            return jsonify({"ok": True, "status": "running", "message": "A build is already in progress."})
        if _find_prism_llama_server():
            return jsonify({"ok": True, "status": "done", "message": "llama-server-prism is already installed."})

        base_dir = os.path.dirname(os.path.abspath(__file__))
        bin_dir = os.path.join(base_dir, "bin")
        build_dir = os.path.join(base_dir, ".llama_prism_build")
        os.makedirs(bin_dir, exist_ok=True)

        cmd = (
            f"set -e; "
            f"echo '[AUTOFIX] Starting PrismML llama.cpp CUDA build for PTQ1_0 support...' >> /tmp/colibri.log; "
            f"if [ ! -d '{build_dir}' ]; then git clone --depth 1 https://github.com/PrismML-Eng/llama.cpp.git '{build_dir}' >> /tmp/colibri.log 2>&1; fi; "
            f"cmake -S '{build_dir}' -B '{build_dir}/build' -DGGML_CUDA=ON -DLLAMA_BUILD_SERVER=ON -DLLAMA_BUILD_TESTS=OFF >> /tmp/colibri.log 2>&1; "
            f"cmake --build '{build_dir}/build' --target llama-server -j$(nproc) >> /tmp/colibri.log 2>&1; "
            f"cp -f '{build_dir}/build/bin/llama-server' '{bin_dir}/llama-server-prism'; "
            f"chmod +x '{bin_dir}/llama-server-prism'; "
            f"echo '[AUTOFIX] COMPLETE: llama-server-prism installed at {bin_dir}/llama-server-prism' >> /tmp/colibri.log"
        )
        proc = subprocess.Popen(["/bin/bash", "-lc", cmd])
        _AUTOFIX_STATE.update({"running": True, "status": "running", "pid": proc.pid, "message": "Building PrismML llama-server-prism with CUDA (watch Colibrì Engine Stream)..."})

        def _watch_prism(p):
            rc = p.wait()
            _AUTOFIX_STATE["running"] = False
            if rc == 0 and _find_prism_llama_server():
                _AUTOFIX_STATE["status"] = "done"
                _AUTOFIX_STATE["message"] = "PrismML llama-server-prism installed. Rescanning models..."
            else:
                _AUTOFIX_STATE["status"] = "error"
                _AUTOFIX_STATE["message"] = f"PrismML build exited with code {rc}. Check /tmp/colibri.log."

        import threading as _th
        _th.Thread(target=_watch_prism, args=(proc,), daemon=True).start()
        return jsonify({"ok": True, "status": "running", "message": _AUTOFIX_STATE["message"]})

    if fix_type == "install_llama_cpp":
        if _AUTOFIX_STATE["running"]:
            return jsonify({"ok": True, "status": "running", "message": "llama-server build is already in progress."})
        _existing_bin = _find_llama_server()
        if _existing_bin and _llama_server_build_num(_existing_bin) >= 12973 and not data.get("force_upgrade"):
            return jsonify({"ok": True, "status": "done", "message": "llama-server is already up to date (b12973+)."})

        base_dir = os.path.dirname(os.path.abspath(__file__))
        bin_dir = os.path.join(base_dir, "bin")
        build_dir = os.path.join(base_dir, ".llama_build")
        os.makedirs(bin_dir, exist_ok=True)

        cmd = (
            f"set -e; "
            f"echo '[AUTOFIX] Starting llama.cpp CUDA build for GGUF support...' >> /tmp/colibri.log; "
            f"if [ ! -d '{build_dir}' ]; then git clone --depth 1 https://github.com/ggml-org/llama.cpp.git '{build_dir}' >> /tmp/colibri.log 2>&1; fi; "
            f"cmake -S '{build_dir}' -B '{build_dir}/build' -DGGML_CUDA=ON -DLLAMA_BUILD_SERVER=ON -DLLAMA_BUILD_TESTS=OFF >> /tmp/colibri.log 2>&1; "
            f"cmake --build '{build_dir}/build' --target llama-server -j$(nproc) >> /tmp/colibri.log 2>&1; "
            f"cp -f '{build_dir}/build/bin/llama-server' '{bin_dir}/llama-server'; "
            f"chmod +x '{bin_dir}/llama-server'; "
            f"echo '[AUTOFIX] COMPLETE: llama-server installed at {bin_dir}/llama-server' >> /tmp/colibri.log"
        )
        proc = subprocess.Popen(["/bin/bash", "-lc", cmd])
        _AUTOFIX_STATE.update({"running": True, "status": "running", "pid": proc.pid, "message": "Building llama-server with CUDA (watch Engine Stream logs)..."})

        def _watch(p):
            rc = p.wait()
            _AUTOFIX_STATE["running"] = False
            if rc == 0 and _find_llama_server():
                _AUTOFIX_STATE["status"] = "done"
                _AUTOFIX_STATE["message"] = "llama-server installed successfully. Rescanning models..."
            else:
                _AUTOFIX_STATE["status"] = "error"
                _AUTOFIX_STATE["message"] = f"Build exited with code {rc}. Check /tmp/colibri.log for details."

        import threading as _th
        _th.Thread(target=_watch, args=(proc,), daemon=True).start()
        return jsonify({"ok": True, "status": "running", "message": _AUTOFIX_STATE["message"]})

    if fix_type == "quant_convert_info":
        model_path = data.get("model_path", "").strip()
        if not model_path or not os.path.isdir(model_path):
            return jsonify({"ok": False, "status": "error", "message": f"Invalid model directory: {model_path}"}), 400
        if _AUTOFIX_STATE["running"]:
            return jsonify({"ok": True, "status": "running", "message": "Another Auto-Fix job is already running."})

        base_dir = os.path.dirname(os.path.abspath(__file__))
        build_dir = os.path.join(base_dir, ".llama_build")
        converter = os.path.join(build_dir, "convert_hf_to_gguf.py")
        model_name = os.path.basename(model_path.rstrip("/"))
        out_gguf = os.path.join(model_path, f"{model_name}-Q8_0.gguf")

        # Self-healing pre-flight + conversion script
        helper_script = os.path.join(base_dir, ".bmas_smart_quant.py")
        import sys as _sys
        with open(helper_script, "w", encoding="utf-8") as _hf:
            _hf.write(r"""
import json, os, shutil, subprocess, sys
from pathlib import Path

model_dir = Path(sys.argv[1])
converter = Path(sys.argv[2])
out_gguf = Path(sys.argv[3])

def log(msg):
    print(f"[AUTOFIX] {msg}", flush=True)

log(f"Auditing checkpoint: {model_dir.name}")

# 1. Check config.json & tokenizer files
cfg_path = model_dir / "config.json"
if not cfg_path.is_file():
    log("FAIL: config.json is missing. This directory is not a complete Hugging Face checkpoint.")
    sys.exit(2)

has_tok = any((model_dir / f).is_file() for f in ("tokenizer.json", "tokenizer.model", "vocab.json"))
if not has_tok:
    log("FAIL: Missing tokenizer files (tokenizer.json / vocab.json / tokenizer.model). Ensure all model weight shards and tokenizer files are completely downloaded to the target directory.")
    sys.exit(3)

# 2. Check safetensors index & shard integrity
idx_path = model_dir / "model.safetensors.index.json"
missing_shards = []
corrupt_shards = []
if idx_path.is_file():
    try:
        idx_data = json.loads(idx_path.read_text(encoding="utf-8"))
        shards = sorted(set(idx_data.get("weight_map", {}).values()))
        log(f"Manifest lists {len(shards)} safetensors shard(s). Verifying on disk...")
        for s in shards:
            sp = model_dir / s
            if not sp.is_file():
                missing_shards.append(s)
            elif sp.stat().st_size < 1024 * 1024:
                corrupt_shards.append(s)
    except Exception as e:
        log(f"WARN: Could not parse model.safetensors.index.json: {e}")

if missing_shards or corrupt_shards:
    log(f"INCOMPLETE CHECKPOINT: {len(missing_shards)} missing shard(s), {len(corrupt_shards)} truncated/LFS-pointer shard(s).")
    if missing_shards:
        log(f"Example missing shard: {missing_shards[0]}")
    free_gb = shutil.disk_usage(model_dir).free / (1024 ** 3)
    log(f"Free space on target drive: {free_gb:.1f} GiB.")
    log("FAIL: Missing tokenizer files (tokenizer.json / vocab.json / tokenizer.model). Ensure all model weight shards and tokenizer files are completely downloaded to the target directory.")
    sys.exit(3)

# 3. Auto-install missing Python converter dependencies
for pkg in ("gguf", "sentencepiece", "protobuf", "tiktoken"):
    rc = subprocess.run([sys.executable, "-c", f"import {pkg}"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).returncode
    if rc != 0:
        log(f"Installing missing Python dependency: {pkg}...")
        subprocess.run([sys.executable, "-m", "pip", "install", "-q", pkg], check=False)

# 4. Verify converter exists and run conversion
if not converter.is_file():
    log(f"FAIL: {converter} not found. Run GGUF llama-server build first.")
    sys.exit(4)

log(f"All shards verified. Converting {model_dir.name} -> {out_gguf.name} (Q8_0)...")
rc = subprocess.run([sys.executable, str(converter), str(model_dir), "--outfile", str(out_gguf), "--outtype", "q8_0"]).returncode
if rc != 0:
    log(f"FAIL: Converter exited with code {rc}. Model architecture may require a newer llama.cpp or native Colibri quantizer.")
    sys.exit(rc)

log(f"COMPLETE: Successfully created {out_gguf}")
""")

        proc = subprocess.Popen(
            [_sys.executable, helper_script, model_path, converter, out_gguf],
            stdout=open("/tmp/colibri.log", "a"),
            stderr=subprocess.STDOUT,
        )
        _AUTOFIX_STATE.update({
            "running": True,
            "status": "running",
            "pid": proc.pid,
            "message": f"Auditing & converting {model_name} (watch Colibrì Engine Stream)..."
        })

        def _watch_quant(p, name):
            rc = p.wait()
            _AUTOFIX_STATE["running"] = False
            if rc == 0:
                _AUTOFIX_STATE["status"] = "done"
                _AUTOFIX_STATE["message"] = f"{name} converted successfully. Rescanning models..."
            elif rc == 3:
                _AUTOFIX_STATE["status"] = "error"
                _AUTOFIX_STATE["message"] = f"{name} has missing/incomplete shards. See Colibrì Engine Stream for remediation."
            else:
                _AUTOFIX_STATE["status"] = "error"
                _AUTOFIX_STATE["message"] = f"Audit/conversion stopped (exit {rc}). Check Colibrì Engine Stream logs."

        import threading as _th
        _th.Thread(target=_watch_quant, args=(proc, model_name), daemon=True).start()
        return jsonify({"ok": True, "status": "running", "message": _AUTOFIX_STATE["message"]})

    return jsonify({"ok": False, "status": "info", "message": "Unknown fix_type requested."})


@app.route("/api/model/autofix/status", methods=["GET"])
def api_model_autofix_status():
    return jsonify(_AUTOFIX_STATE)


@app.route("/api/launch_gguf", methods=["POST"])
def api_launch_gguf():
    data = request.json or {}
    model_dir = data.get("path", "").strip()
    llama_bin = _find_prism_llama_server() if _is_ptq1_dir(target_path if "target_path" in locals() else model_dir) else _find_llama_server()
    if not llama_bin:
        return jsonify({"error": "llama-server not installed. Click Fix & Rescan first."}), 400
    ggufs = sorted(f for f in _glob.glob(os.path.join(model_dir, "*.gguf")) if "mmproj" not in os.path.basename(f).lower())
    if not ggufs:
        return jsonify({"error": f"No .gguf file found in {model_dir}"}), 400
    model_file = ggufs[0]
    port = str(CURRENT_ENGINE_PORT)
    _bmas_partition_spawn(
        [llama_bin, "--metrics", "-m", model_file, "--host", "::", "--port", port, *_auto_ngl_args(model_file), *_kv_engine_args(model_file)],
        stdout=open("/tmp/colibri.log", "a"),
        stderr=subprocess.STDOUT,
    )
    return jsonify({"ok": True, "message": f"Launched GGUF {os.path.basename(model_file)} on port :{port}"})



# === BMAS_CORTEX_MOE_TELEMETRY ===
import json
import re as _bmas_re
import struct as _bmas_struct
import urllib.request as _bmas_urlreq
from flask import send_from_directory as _bmas_send_from_dir

_BMAS_GGUF_META_CACHE = {}

def _bmas_read_gguf_dims(path):
    if not path or not os.path.isfile(path):
        return {}
    try:
        mtime = os.path.getmtime(path)
    except OSError:
        return {}
    cache_key = (path, mtime)
    if cache_key in _BMAS_GGUF_META_CACHE:
        return _BMAS_GGUF_META_CACHE[cache_key]

    out = {}
    scalar_fmt = {
        0: ("<B", 1), 1: ("<b", 1), 2: ("<H", 2), 3: ("<h", 2),
        4: ("<I", 4), 5: ("<i", 4), 6: ("<f", 4), 7: ("<?", 1),
        10: ("<Q", 8), 11: ("<q", 8), 12: ("<d", 8),
    }

    def _skip_val(f, vtype):
        if vtype in scalar_fmt:
            f.seek(scalar_fmt[vtype][1], 1)
        elif vtype == 8:
            slen = _bmas_struct.unpack("<Q", f.read(8))[0]
            f.seek(slen, 1)
        elif vtype == 9:
            etype, cnt = _bmas_struct.unpack("<IQ", f.read(12))
            if etype in scalar_fmt:
                f.seek(cnt * scalar_fmt[etype][1], 1)
            elif etype == 8:
                for _ in range(cnt):
                    slen = _bmas_struct.unpack("<Q", f.read(8))[0]
                    f.seek(slen, 1)
            else:
                for _ in range(cnt):
                    _skip_val(f, etype)

    try:
        with open(path, "rb") as f:
            if f.read(4) != b"GGUF":
                _BMAS_GGUF_META_CACHE[cache_key] = out
                return out
            ver, _ntensors, nkv = _bmas_struct.unpack("<IQQ", f.read(20))
            if ver not in (2, 3):
                _BMAS_GGUF_META_CACHE[cache_key] = out
                return out
            for _ in range(min(nkv, 2048)):
                klen = _bmas_struct.unpack("<Q", f.read(8))[0]
                k = f.read(klen).decode("utf-8", errors="ignore")
                vtype = _bmas_struct.unpack("<I", f.read(4))[0]
                if (
                    k.startswith("tokenizer.")
                    and any(x.endswith(".block_count") for x in out)
                    and any(x.endswith(".attention.head_count") for x in out)
                ):
                    break
                want = (
                    k == "general.architecture"
                    or k.endswith(".block_count")
                    or k.endswith(".attention.head_count")
                    or k.endswith(".embedding_length")
                    or k.endswith(".expert_count")
                )
                if want and vtype in scalar_fmt:
                    fmt, sz = scalar_fmt[vtype]
                    out[k] = _bmas_struct.unpack(fmt, f.read(sz))[0]
                elif want and vtype == 8:
                    slen = _bmas_struct.unpack("<Q", f.read(8))[0]
                    out[k] = f.read(slen).decode("utf-8", errors="ignore")
                else:
                    _skip_val(f, vtype)
    except Exception:
        pass

    _BMAS_GGUF_META_CACHE[cache_key] = out
    return out

@app.route("/assets/<path:filename>", methods=["GET"])
def bmas_serve_assets(filename):
    return _bmas_send_from_dir(os.path.join(os.path.dirname(os.path.abspath(__file__)), "assets"), filename)

@app.route("/api/cortex/telemetry", methods=["GET"])
def api_cortex_telemetry():
    engine_port = str(request.args.get("port") or CURRENT_ENGINE_PORT)
    model_name = "unknown-model"
    model_path = ""
    model_meta = {}

    try:
        with _bmas_urlreq.urlopen(f"http://127.0.0.1:{engine_port}/v1/models", timeout=0.3) as r:
            mdata = json.loads(r.read().decode("utf-8", errors="ignore"))
            items = mdata.get("data") or []
            if items and isinstance(items[0], dict):
                raw_id = items[0].get("id") or model_name
                if os.path.isabs(raw_id):
                    model_path = raw_id
                model_name = os.path.basename(raw_id) or raw_id
                if isinstance(items[0].get("meta"), dict):
                    model_meta = items[0]["meta"]
    except Exception:
        pass

    props_data = {}
    try:
        with _bmas_urlreq.urlopen(f"http://127.0.0.1:{engine_port}/props", timeout=0.3) as r:
            props_data = json.loads(r.read().decode("utf-8", errors="ignore"))
            mp = props_data.get("model_path", "") or props_data.get("model_alias", "")
            if mp:
                if os.path.isabs(mp):
                    model_path = mp
                if model_name == "unknown-model":
                    model_name = os.path.basename(mp) or mp
    except Exception:
        pass

    # Path 1: Colibri MoE engine (/experts)
    try:
        with _bmas_urlreq.urlopen(f"http://127.0.0.1:{engine_port}/experts", timeout=0.35) as r:
            edata = json.loads(r.read().decode("utf-8", errors="ignore"))
        rows = int(edata.get("rows", 0))
        cols = int(edata.get("cols", 0))
        total = rows * cols
        if total > 0:
            map_hex = edata.get("map", "")
            hits_hex = edata.get("hits", "")
            seq = int(edata.get("seq", 0))
            try:
                raw_map = bytes.fromhex(map_hex)
            except Exception:
                raw_map = b""
            try:
                raw_hits = bytes.fromhex(hits_hex) if hits_hex else b""
            except Exception:
                raw_hits = b""

            hit_state = globals().setdefault("_BMAS_CORTEX_HIT_STATE", {})
            state_key = (model_name, total)
            if hit_state.get("key") != state_key:
                hit_state.clear()
                hit_state["key"] = state_key
                hit_state["seq"] = -1
                hit_state["counts"] = [0] * total
            seq_changed = (seq != hit_state["seq"])
            if seq_changed:
                hit_state["seq"] = seq
            hit_counts = hit_state["counts"]

            tiers = []
            heat = []
            tier_counts = {"disk": 0, "ram": 0, "vram": 0}
            for i in range(total):
                b = raw_map[i] if i < len(raw_map) else 0
                t = (b >> 6) & 0x03
                h = b & 0x3F
                if h == 0 and raw_hits:
                    bi = i >> 3
                    if bi < len(raw_hits) and ((raw_hits[bi] >> (i & 7)) & 1):
                        if seq_changed:
                            hit_counts[i] = min(63, hit_counts[i] + 1)
                        h = min(63, max(1, hit_counts[i]) * 6 + t * 8)
                tiers.append(t)
                heat.append(h)
                if t == 2:
                    tier_counts["vram"] += 1
                elif t == 1:
                    tier_counts["ram"] += 1
                else:
                    tier_counts["disk"] += 1

            layer_labels = [78 if r == rows - 1 else r + 3 for r in range(rows)]
            return jsonify({
                "available": True,
                "mode": "moe",
                "engine": "colibri",
                "engine_port": int(engine_port),
                "model": model_name,
                "layers": rows,
                "experts": cols,
                "layer_labels": layer_labels,
                "bank_size": 32 if cols >= 128 else 16,
                "seq": seq,
                "tiers": tiers,
                "tier_counts": tier_counts,
                "heat": heat
            })
    except Exception:
        pass

    # Path 2: llama.cpp / Prism Dense Transformer (/slots + /props + real GGUF header dims)
    slots = []
    slots_ok = False
    try:
        with _bmas_urlreq.urlopen(f"http://127.0.0.1:{engine_port}/slots", timeout=0.35) as r:
            sdata = json.loads(r.read().decode("utf-8", errors="ignore"))
            if isinstance(sdata, list):
                slots = sdata
                slots_ok = True
    except Exception:
        pass

    if slots_ok or props_data:
        gguf_dims = _bmas_read_gguf_dims(model_path)
        arch = str(gguf_dims.get("general.architecture", "") or "")
        exact_layers = next((int(v) for k, v in gguf_dims.items() if k.endswith(".block_count") and int(v) > 0), 0)
        exact_heads = next((int(v) for k, v in gguf_dims.items() if k.endswith(".attention.head_count") and int(v) > 0), 0)
        exact_embd = next((int(v) for k, v in gguf_dims.items() if k.endswith(".embedding_length") and int(v) > 0), 0)

        n_params = int(model_meta.get("n_params", 0) or 0)
        n_embd = int(model_meta.get("n_embd", 0) or exact_embd or 0)
        ftype = str(model_meta.get("ftype") or props_data.get("model_ftype") or "")
        params_b = round(n_params / 1e9, 1) if n_params > 0 else 0.0
        if params_b == 0.0:
            m_b = _bmas_re.search(r'(\d+(?:\.\d+)?)\s*[bB](?:[^a-zA-Z0-9]|$)', model_name)
            if m_b:
                params_b = float(m_b.group(1))

        if exact_layers > 0:
            rows = exact_layers
        elif params_b >= 50:
            rows = 64
        elif params_b >= 20:
            rows = 48
        elif params_b >= 7:
            rows = 32
        else:
            rows = 24

        if exact_heads > 0:
            cols = exact_heads
            col_unit = "H"
        else:
            cols = max(16, min(64, int(n_embd // 128))) if n_embd > 0 else 32
            col_unit = "C"

        is_processing = False
        active_slots = 0
        n_ctx = 0
        n_prompt_tokens = 0
        n_prompt_processed = 0
        n_prompt_cache = 0
        seq_id = 0

        for s in slots:
            if not isinstance(s, dict):
                continue
            if s.get("is_processing"):
                is_processing = True
                active_slots += 1
            n_ctx = max(n_ctx, int(s.get("n_ctx", 0) or 0))
            n_prompt_tokens += int(s.get("n_prompt_tokens", 0) or 0)
            n_prompt_processed += int(s.get("n_prompt_tokens_processed", 0) or 0)
            n_prompt_cache += int(s.get("n_prompt_tokens_cache", 0) or 0)
            seq_id = max(seq_id, int(s.get("id_task", 0) or 0))

        return jsonify({
            "available": True,
            "mode": "dense",
            "engine": "llama.cpp",
            "engine_port": int(engine_port),
            "model": model_name,
            "layers": rows,
            "experts": cols,
            "bank_size": 8 if cols >= 16 else 4,
            "seq": seq_id,
            "dense": {
                "is_processing": is_processing,
                "active_slots": active_slots,
                "total_slots": len(slots) or int(props_data.get("total_slots", 1) or 1),
                "n_ctx": n_ctx,
                "n_prompt_tokens": n_prompt_tokens,
                "n_prompt_processed": n_prompt_processed,
                "n_prompt_cache": n_prompt_cache,
                "params_b": params_b,
                "n_embd": n_embd,
                "arch": arch,
                "ftype": ftype,
                "col_unit": col_unit,
                "exact_gguf": exact_layers > 0
            }
        })

    return jsonify({
        "available": False,
        "mode": "none",
        "engine_port": int(engine_port),
        "model": model_name,
        "layers": 0,
        "experts": 0,
        "reason": f"No active Colibri or llama.cpp engine detected on :{engine_port}"
    })

@app.route("/api/cortex/atlas", methods=["GET"])
def api_cortex_atlas():
    engine_port = str(request.args.get("port") or CURRENT_ENGINE_PORT)
    try:
        with _bmas_urlreq.urlopen(f"http://127.0.0.1:{engine_port}/experts.json", timeout=0.6) as r:
            adata = json.loads(r.read().decode("utf-8", errors="ignore"))
            return jsonify({"available": True, "experts": adata.get("experts", {})})
    except Exception:
        return jsonify({"available": False, "experts": {}})

# === BMAS_THREADS_AUTOTUNE_AND_CPU_TELEMETRY ===
_BMAS_THREADS_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), ".threads_autotune.json")
_BMAS_PREV_CPU_STAT = {}

def _bmas_probe_cpu_info():
    model = "Unknown CPU"
    phys_pairs = set()
    logical = 0
    phys_id = "0"
    core_id = None
    try:
        with open("/proc/cpuinfo", "r", encoding="utf-8", errors="ignore") as f:
            for line in f:
                if line.startswith("model name") and model == "Unknown CPU":
                    model = line.split(":", 1)[1].strip()
                elif line.startswith("processor"):
                    logical += 1
                    phys_id = "0"
                    core_id = None
                elif line.startswith("physical id"):
                    phys_id = line.split(":", 1)[1].strip()
                elif line.startswith("core id"):
                    core_id = line.split(":", 1)[1].strip()
                    phys_pairs.add((phys_id, core_id))
    except Exception:
        pass
    if logical <= 0:
        logical = os.cpu_count() or 1
    physical = len(phys_pairs) if phys_pairs else max(1, logical // 2)
    reserve = 2 if physical >= 8 else (1 if physical >= 2 else 0)
    safe_t = max(1, physical - reserve)
    return {"model": model, "physical_cores": physical, "logical_cores": logical, "safe_t": safe_t}

def _bmas_load_threads_state():
    info = _bmas_probe_cpu_info()
    state = {"enabled": True, "safe_t": info["safe_t"], **info}
    try:
        if os.path.exists(_BMAS_THREADS_FILE):
            with open(_BMAS_THREADS_FILE, "r", encoding="utf-8") as f:
                saved = json.load(f)
            if isinstance(saved.get("enabled"), bool):
                state["enabled"] = saved["enabled"]
    except Exception:
        pass
    return state

def _bmas_save_threads_state(enabled):
    info = _bmas_probe_cpu_info()
    state = {"enabled": bool(enabled), "safe_t": info["safe_t"]}
    with open(_BMAS_THREADS_FILE, "w", encoding="utf-8") as f:
        json.dump(state, f)
    return {**state, **info}

def _bmas_read_per_core_pct():
    global _BMAS_PREV_CPU_STAT
    curr = {}
    try:
        with open("/proc/stat", "r", encoding="utf-8") as f:
            for line in f:
                if line.startswith("cpu") and len(line) > 3 and line[3].isdigit():
                    parts = line.split()
                    cid = parts[0]
                    vals = [int(x) for x in parts[1:9]]
                    idle = vals[3] + (vals[4] if len(vals) > 4 else 0)
                    total = sum(vals)
                    curr[cid] = (idle, total)
    except Exception:
        return []
    pcts = []
    for cid in sorted(curr.keys(), key=lambda k: int(k[3:])):
        idle, total = curr[cid]
        prev = _BMAS_PREV_CPU_STAT.get(cid)
        if prev:
            d_idle = idle - prev[0]
            d_total = total - prev[1]
            pct = 0.0 if d_total <= 0 else max(0.0, min(100.0, (1.0 - d_idle / d_total) * 100.0))
        else:
            pct = 0.0
        pcts.append(round(pct, 1))
    _BMAS_PREV_CPU_STAT = curr
    return pcts

def _bmas_active_llama_threads():
    try:
        out = subprocess.check_output(["ps", "-eo", "args"], stderr=subprocess.DEVNULL).decode("utf-8", errors="ignore")
        for line in out.splitlines():
            if "llama-server" in line and "grep" not in line:
                toks = line.split()
                for i, tok in enumerate(toks):
                    if tok in ("-t", "--threads") and i + 1 < len(toks):
                        return int(toks[i + 1])
                return "auto"
    except Exception:
        pass
    return None

@app.route("/api/threads_autotune", methods=["GET", "POST"])
def api_threads_autotune():
    if request.method == "POST":
        data = request.json or {}
        st = _bmas_save_threads_state(bool(data.get("enabled", True)))
        return jsonify({"ok": True, **st})
    return jsonify({"ok": True, **_bmas_load_threads_state()})

@app.route("/api/cpu_telemetry", methods=["GET"])
def api_cpu_telemetry():
    st = _bmas_load_threads_state()
    per_core = _bmas_read_per_core_pct()
    active_cores = sum(1 for p in per_core if p >= 12.0)
    avg_pct = round(sum(per_core) / len(per_core), 1) if per_core else 0.0
    return jsonify({
        "ok": True,
        "cpu_model": st["model"],
        "physical_cores": st["physical_cores"],
        "logical_cores": st["logical_cores"],
        "autotune_enabled": st["enabled"],
        "safe_t": st["safe_t"],
        "active_t": _bmas_active_llama_threads(),
        "per_core_pct": per_core,
        "active_cores": active_cores,
        "avg_pct": avg_pct,
    })

# === BMAS_OXMINI_COPILOT_BACKEND ===
@app.route("/api/oxmini/chat", methods=["POST"])
def api_oxmini_chat():
    import shutil, urllib.request
    data = request.get_json(silent=True) or {}
    user_msgs = data.get("messages") or []
    if not user_msgs:
        return jsonify({"ok": False, "error": "No messages provided."}), 400

    port = CURRENT_ENGINE_PORT
    proc = _inspect_running_llama()
    kv = _load_kv_gov()
    cpu = _bmas_load_threads_state()
    per_core = _bmas_read_per_core_pct()
    active_cores = sum(1 for p in per_core if p >= 12.0)
    cpu_avg = round(sum(per_core) / len(per_core), 1) if per_core else 0.0

    gpus = _get_all_gpus()
    total_vram = sum(g.get("vram_total_mib", 0) for g in gpus)
    used_vram = sum(g.get("vram_used_mib", 0) for g in gpus)
    gpu_util = round(sum(g.get("util_pct", 0) for g in gpus) / max(1, len(gpus)), 1)

    shm_info = "unavailable"
    try:
        du = shutil.disk_usage("/dev/shm")
        shm_used_g = round(du.used / (1024 ** 3), 1)
        shm_tot_g = round(du.total / (1024 ** 3), 1)
        shm_pct = round((du.used / max(1, du.total)) * 100, 1)
        shm_info = f"{shm_used_g}G / {shm_tot_g}G ({shm_pct}%)"
    except Exception:
        pass

    staged = []
    try:
        shm_dir = "/dev/shm/colibri_models"
        if os.path.isdir(shm_dir):
            staged = sorted(os.listdir(shm_dir))
    except Exception:
        pass

    gov_prompt = (
        "You are Oxmini, the built-in AI Copilot observing the BMAS Prometheus MoE Controller dashboard. "
        "GUARDRAILS: Only report hardware and system facts from the Live Host Telemetry below. "
        "Never invent metrics or claim features not listed. Be direct, concise, and skip long internal monologues.\n"
        f"LIVE HOST TELEMETRY:\n"
        f"- Active Engine: {'RUNNING' if proc.get('running') else 'STOPPED'} on port :{port} (PID: {proc.get('pid', 'N/A')})\n"
        f"- Loaded Model: {proc.get('model_name', 'None')}\n"
        f"- /dev/shm Zero-Copy RAM Disk: {shm_info} | Staged Models: {', '.join(staged) if staged else 'None'}\n"
        f"- GPU(s): {len(gpus)}x | Util: {gpu_util}% | VRAM: {used_vram} / {total_vram} MiB\n"
        f"- CPU: {cpu.get('model')} ({cpu.get('physical_cores')}C/{cpu.get('logical_cores')}T) | "
        f"Load: {cpu_avg}% ({active_cores}/{cpu.get('logical_cores')} active cores)\n"
        f"- Threads (-t) Auto-Tune: {'ENABLED (safe -t ' + str(cpu.get('safe_t')) + ')' if cpu.get('enabled') else 'ENGINE DEFAULT'} | "
        f"Active -t on engine: {_bmas_active_llama_threads()}\n"
        f"- KV-Cache Governor: {kv.get('ctx_size')} tokens ({str(kv.get('kv_quant', 'f16')).upper()})"
    )

    payload = {
        "model": "local",
        "messages": [{"role": "system", "content": gov_prompt}] + user_msgs[-10:],
        "temperature": 0.3,
        "max_tokens": 2048,
    }
    try:
        req = urllib.request.Request(
            f"http://127.0.0.1:{port}/v1/chat/completions",
            data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=180) as resp:
            res_data = json.loads(resp.read().decode("utf-8", errors="ignore"))
        choice = (res_data.get("choices") or [{}])[0]
        msg = choice.get("message") or {}
        content = (msg.get("content") or "").strip()
        reasoning = (msg.get("reasoning_content") or "").strip()
        if content:
            reply = content
        elif reasoning:
            reply = f"[Reasoning truncated at token cap]\n{reasoning}"
        else:
            reply = "(Empty response from engine)"
        timings = res_data.get("timings") or {}
        ttft_ms = round(float(timings.get("prompt_ms", 0.0)), 1)
        tok_s = round(float(timings.get("predicted_per_second", 0.0)), 2)
        return jsonify({
            "ok": True,
            "reply": reply,
            "port": port,
            "model": proc.get("model_name", "local"),
            "ttft_ms": ttft_ms,
            "tok_s": tok_s,
        })
    except Exception as e:
        return jsonify({
            "ok": False,
            "port": port,
            "error": f"Engine on :{port} unreachable ({e}). Load a model in Prometheus first.",
        }), 503

from bmas_media_preview import preview_bp
app.register_blueprint(preview_bp)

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


