import os
import signal
import socket
import subprocess
from flask import Blueprint, jsonify, request

gpu_bp = Blueprint("gpu_bp", __name__)

GPU_SLOTS = {
    i: {"gpu_id": i, "port": 8000 + i, "pid": None, "model": None, "mode": None, "shm_gb": 0.0, "status": "IDLE"}
    for i in range(8)
}

def port_open(port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.settimeout(0.4)
        return s.connect_ex(("127.0.0.1", port)) == 0

@gpu_bp.route("/api/gpu/<int:gpu_id>/launch", methods=["POST"])
def launch_gpu_worker(gpu_id: int):
    data = request.get_json(force=True)
    port = int(data.get("port", 8000 + gpu_id))
    model_path = data["model_path"]
    mode = data.get("mode", "direct_io")
    shm_gb = float(data.get("shm_gb", 0.0))

    env = os.environ.copy()
    env["CUDA_VISIBLE_DEVICES"] = str(gpu_id)

    cmd = [
        "llama-server",
        "-m", model_path,
        "--host", "0.0.0.0",
        "--port", str(port),
    ]
    proc = subprocess.Popen(cmd, env=env)
    GPU_SLOTS[gpu_id].update({
        "port": port,
        "pid": proc.pid,
        "model": os.path.basename(model_path),
        "mode": mode,
        "shm_gb": shm_gb if mode == "shm" else 0.0,
        "status": "RUNNING",
    })
    return jsonify({"ok": True, "slots": GPU_SLOTS})

@gpu_bp.route("/api/gpu/<int:gpu_id>/<action>", methods=["POST"])
def control_gpu_worker(gpu_id: int, action: str):
    slot = GPU_SLOTS[gpu_id]
    data = request.get_json(silent=True) or {}
    if "port" in data:
        slot["port"] = int(data["port"])

    if action == "detect":
        slot["status"] = "RUNNING" if port_open(slot["port"]) else "IDLE"
    elif action in ("stop", "force") and slot["pid"]:
        sig = signal.SIGKILL if action == "force" else signal.SIGTERM
        try:
            os.kill(slot["pid"], sig)
        except ProcessLookupError:
            pass
        slot.update({"pid": None, "model": None, "shm_gb": 0.0, "status": "IDLE"})

    return jsonify({"ok": True, "slots": GPU_SLOTS})
