import json
import os
import re
import subprocess
import urllib.request


def _parse_proc_cmdline(pid: int) -> dict | None:
    """Auto-discover port and model path for llama-server / llama-server-prism from /proc."""
    try:
        with open(f"/proc/{pid}/cmdline", "rb") as f:
            args = [a.decode("utf-8", errors="ignore") for a in f.read().split(b"\x00") if a]
    except Exception:
        return None

    if not args or "llama-server" not in os.path.basename(args[0]):
        return None

    port = 8080
    model = "unknown"
    for i, arg in enumerate(args):
        if arg in ("--port", "-p") and i + 1 < len(args):
            try:
                port = int(args[i + 1])
            except ValueError:
                pass
        elif arg in ("-m", "--model") and i + 1 < len(args):
            model = os.path.basename(args[i + 1])

    return {
        "port": port,
        "model": model,
        "engine": os.path.basename(args[0]),
    }


def _parse_llama_metrics(port: int) -> dict:
    """Pull live decode/prefill tok/s from llama-server --metrics."""
    metrics = {"decode_tok_s": 0.0, "prompt_tok_s": 0.0, "slots_processing": 0}
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/metrics", timeout=0.5) as resp:
            text = resp.read().decode("utf-8", errors="ignore")
        for key, pattern in [
            ("decode_tok_s", r"llamacpp:predicted_tokens_seconds\s+([0-9.]+)"),
            ("prompt_tok_s", r"llamacpp:prompt_tokens_seconds\s+([0-9.]+)"),
            ("slots_processing", r"llamacpp:requests_processing\s+([0-9.]+)"),
        ]:
            m = re.search(pattern, text)
            if m:
                metrics[key] = float(m.group(1)) if key != "slots_processing" else int(float(m.group(1)))
    except Exception:
        pass
    return metrics


def collect_per_gpu_telemetry(session_registry: dict | None = None) -> dict:
    """
    Join nvidia-smi GPU hardware stats with compute PIDs by gpu_bus_id
    and attach live per-session metrics from llama-server / llama-server-prism.
    """
    session_registry = session_registry or {}

    gpu_cmd = [
        "nvidia-smi",
        "--query-gpu=index,gpu_bus_id,name,memory.used,memory.total,utilization.gpu,temperature.gpu,power.draw",
        "--format=csv,noheader,nounits",
    ]
    app_cmd = [
        "nvidia-smi",
        "--query-compute-apps=gpu_bus_id,pid,process_name,used_memory",
        "--format=csv,noheader,nounits",
    ]

    gpus_by_bus = {}
    gpu_out = subprocess.check_output(gpu_cmd, text=True).strip().splitlines()
    for line in gpu_out:
        if not line.strip():
            continue
        idx, bus_id, name, used, total, util, temp, power = [x.strip() for x in line.split(",")]
        gpus_by_bus[bus_id] = {
            "index": int(idx),
            "bus_id": bus_id,
            "name": name,
            "vram_used_mib": int(used),
            "vram_total_mib": int(total),
            "gpu_util_pct": int(util),
            "temp_c": int(temp),
            "power_w": float(power),
            "processes": [],
            "sessions": [],
        }

    app_out = subprocess.check_output(app_cmd, text=True).strip().splitlines()
    for line in app_out:
        if not line.strip():
            continue
        bus_id, pid_s, proc_name, used_mem = [x.strip() for x in line.split(",")]
        if bus_id not in gpus_by_bus:
            continue
        pid = int(pid_s)
        gpus_by_bus[bus_id]["processes"].append({
            "pid": pid,
            "process_name": proc_name,
            "vram_mib": int(used_mem),
        })

        meta = session_registry.get(pid) or _parse_proc_cmdline(pid)
        if meta:
            live = _parse_llama_metrics(meta["port"])
            gpus_by_bus[bus_id]["sessions"].append({
                "pid": pid,
                "model": meta["model"],
                "engine": meta["engine"],
                "port": meta["port"],
                "vram_mib": int(used_mem),
                **live,
            })

    gpus = sorted(gpus_by_bus.values(), key=lambda g: g["index"])
    aggregate = {
        "gpu_count": len(gpus),
        "vram_used_mib": sum(g["vram_used_mib"] for g in gpus),
        "vram_total_mib": sum(g["vram_total_mib"] for g in gpus),
        "avg_util_pct": round(sum(g["gpu_util_pct"] for g in gpus) / max(len(gpus), 1), 1),
        "total_power_w": round(sum(g["power_w"] for g in gpus), 2),
        "active_sessions": sum(len(g["sessions"]) for g in gpus),
    }
    return {"aggregate": aggregate, "gpus": gpus}


if __name__ == "__main__":
    print(json.dumps(collect_per_gpu_telemetry(), indent=2))
