#!/usr/bin/env python3
"""
Prometheus / Blender MCP Pre-Flight & Live Diagnostic Tool
Copyright (c) Bare Metal Applied Science LLC
"""

import argparse
import glob
import json
import os
import re
import socket
import subprocess
import sys
import time
import urllib.request

PROM_PORTS = (8000, 8001, 8002, 8003)
BRIDGE_PATH = os.path.abspath(os.environ.get("BMAS_BRIDGE_PATH") or os.path.join(os.environ.get("PROMETHEUS_HOME") or os.environ.get("BMAS_HOME") or os.path.dirname(os.path.abspath(__file__)), "blender_mcp_launcher.py"))
RENDER_DIR = os.path.abspath(os.environ.get("BMAS_RENDER_DIR") or os.path.join(os.environ.get("PROMETHEUS_HOME") or os.environ.get("BMAS_HOME") or os.path.dirname(os.path.abspath(__file__)), "renders"))
LXC_NAME = "blender-mcp"


def run_cmd(cmd, timeout=5):
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
        return p.returncode, p.stdout.strip(), p.stderr.strip()
    except subprocess.TimeoutExpired:
        return 124, "", f"timeout after {timeout}s"
    except FileNotFoundError:
        return 127, "", f"command not found: {cmd[0]}"
    except Exception as e:
        return 1, "", str(e)


def http_json(url, timeout=2.0):
    with urllib.request.urlopen(url, timeout=timeout) as r:
        return r.status, json.loads(r.read().decode("utf-8", errors="ignore"))


def blender_exec(code, timeout=6.0):
    with socket.create_connection(("127.0.0.1", 9876), timeout=3.0) as s:
        s.settimeout(timeout)
        s.sendall(json.dumps({"type": "execute_code", "params": {"code": code}}).encode())
        chunks = []
        while True:
            d = s.recv(65536)
            if not d:
                break
            chunks.append(d)
            try:
                return json.loads(b"".join(chunks).decode("utf-8", errors="ignore"))
            except json.JSONDecodeError:
                continue
    return {"status": "error", "message": "Empty response from :9876"}


def add_check(results, name, status, detail, data=None):
    entry = {"name": name, "status": status, "detail": detail}
    if data is not None:
        entry["data"] = data
    results.append(entry)


def check_services(results):
    for svc in ("blender-mcp-8088.service", "blender-mcp-container.service"):
        rc, out, err = run_cmd(["systemctl", "is-active", svc], timeout=3)
        st = "PASS" if rc == 0 and out == "active" else "FAIL"
        add_check(results, f"service:{svc}", st, out or err or "inactive")


def check_gpu_vram(results):
    rc, out, err = run_cmd([
        "nvidia-smi",
        "--query-gpu=name,utilization.gpu,memory.used,memory.total,memory.free",
        "--format=csv,noheader,nounits",
    ], timeout=4)
    if rc != 0 or not out:
        add_check(results, "gpu:vram", "FAIL", err or "nvidia-smi failed")
        return

    parts = [x.strip() for x in out.splitlines()[0].split(",")]
    name, util, used, total, free = parts[0], int(parts[1]), int(parts[2]), int(parts[3]), int(parts[4])

    _, procs_out, _ = run_cmd([
        "nvidia-smi",
        "--query-compute-apps=pid,process_name,used_memory",
        "--format=csv,noheader",
    ], timeout=4)
    procs = [line.strip() for line in procs_out.splitlines() if line.strip()]

    st = "WARN" if free < 1500 else "PASS"
    note = " (low headroom for Cycles volumetrics)" if free < 1500 else ""
    add_check(
        results,
        "gpu:vram",
        st,
        f"{name} | {util}% util | {used}/{total} MiB used ({free} MiB free){note}",
        {"name": name, "util_pct": util, "used_mib": used, "total_mib": total, "free_mib": free, "compute_apps": procs},
    )


def check_inference(results, preferred_port=None):
    ports = [preferred_port] if preferred_port else list(PROM_PORTS)
    found_port = None
    model_id = ""
    for p in ports:
        try:
            code, body = http_json(f"http://127.0.0.1:{p}/v1/models", timeout=1.5)
            if code == 200:
                found_port = p
                if body.get("models"):
                    model_id = body["models"][0].get("name") or body["models"][0].get("model") or ""
                elif body.get("data"):
                    model_id = body["data"][0].get("id", "")
                break
        except Exception:
            continue

    if not found_port:
        add_check(results, "llm:endpoint", "FAIL", f"No live OpenAI /v1/models endpoint on ports {ports}")
        return

    slot_port = (18000 + (found_port - 8000)) if 8000 <= found_port <= 8003 else found_port
    n_ctx = None
    busy = None
    try:
        _, slots = http_json(f"http://127.0.0.1:{slot_port}/slots", timeout=2.0)
        if isinstance(slots, list) and slots:
            n_ctx = slots[0].get("n_ctx")
            busy = bool(slots[0].get("is_processing"))
    except Exception:
        pass

    state_str = "BUSY" if busy is True else ("IDLE" if busy is False else "READY")
    ctx_str = f"n_ctx={n_ctx}" if n_ctx else "n_ctx=unknown"
    st = "WARN" if busy else "PASS"
    add_check(
        results,
        "llm:endpoint",
        st,
        f":{found_port} ({state_str}, {ctx_str}) | model={os.path.basename(model_id) or model_id}",
        {"port": found_port, "slot_port": slot_port, "state": state_str, "n_ctx": n_ctx, "model": model_id},
    )


def check_bridge_8088(results):
    try:
        _, tel = http_json("http://127.0.0.1:8088/telemetry", timeout=2.5)
        add_check(
            results,
            "bridge:8088_telemetry",
            "PASS",
            f"active_port=:{tel.get('active_port')} detected=:{tel.get('detected_port')} llm={tel.get('llm_state')} pngs={tel.get('png_frames')} job={tel.get('active_job')}",
            tel,
        )
    except Exception as e:
        add_check(results, "bridge:8088_telemetry", "FAIL", f"http://127.0.0.1:8088/telemetry failed: {e}")

    if not os.path.exists(BRIDGE_PATH):
        add_check(results, "bridge:config_audit", "FAIL", f"{BRIDGE_PATH} not found")
        return

    src = open(BRIDGE_PATH, "r", encoding="utf-8", errors="ignore").read()
    issues = []
    if re.search(r'"max_tokens"\s*:', src):
        issues.append("hardcoded max_tokens cap found")

    required_guards = {
        "NISHITA->MULTIPLE_SCATTERING": "MULTIPLE_SCATTERING",
        "dust_density guard": "dust_density",
        "read_factory_settings guard": "read_homefile(use_empty=True)",
        "cycles.preferences guard": "addons['cycles'].preferences",
        "active_object guard": "view_layer.objects.active",
        "use_sequencer guard": ".render.use_sequencer",
        "OPTIX->CUDA guard": "compute_device_type = 'CUDA'",
    }
    missing = [label for label, token in required_guards.items() if token not in src]
    if missing:
        issues.append("missing sanitizers: " + ", ".join(missing))

    if issues:
        add_check(results, "bridge:config_audit", "FAIL", "; ".join(issues))
    else:
        add_check(results, "bridge:config_audit", "PASS", "Uncapped KV + all 7 Blender 5.1/CUDA sanitizers present")


def check_lxc_and_mount(results):
    rc, cfg, err = run_cmd(["lxc", "config", "show", LXC_NAME, "--expanded"], timeout=5)
    if rc != 0:
        add_check(results, "lxc:config", "FAIL", err or f"Unable to inspect {LXC_NAME}")
        return

    has_nvidia = 'nvidia.runtime: "true"' in cfg or "nvidia.runtime: true" in cfg
    has_gpu = "type: gpu" in cfg
    has_mount = RENDER_DIR in cfg

    rc_lib, libs, _ = run_cmd([
        "lxc", "exec", LXC_NAME, "--", "sh", "-c",
        "ldconfig -p 2>/dev/null | grep -iE 'libcuda\\.so|libnvoptix\\.so' || true",
    ], timeout=5)
    has_cuda_lib = "libcuda.so" in libs
    has_optix_lib = "libnvoptix.so" in libs

    issues = []
    if not has_nvidia:
        issues.append("nvidia.runtime not true")
    if not has_gpu:
        issues.append("no LXC gpu device")
    if not has_cuda_lib:
        issues.append("libcuda.so missing in container")
    if not has_mount:
        issues.append(f"{RENDER_DIR} not mounted in LXC config")

    st = "FAIL" if issues else "PASS"
    optix_note = "OPTIX=present" if has_optix_lib else "OPTIX=absent (CUDA required)"
    detail = "; ".join(issues) if issues else f"nvidia.runtime=true, gpu attached, libcuda=present, {optix_note}"
    add_check(results, "lxc:gpu_runtime", st, detail, {
        "nvidia_runtime": has_nvidia,
        "gpu_device": has_gpu,
        "libcuda": has_cuda_lib,
        "libnvoptix": has_optix_lib,
        "render_mount_configured": has_mount,
    })

    # Live round-trip mount check
    probe_name = f".diag_mount_{os.getpid()}"
    probe_path = os.path.join(RENDER_DIR, probe_name)
    rc_t, _, err_t = run_cmd(["lxc", "exec", LXC_NAME, "--", "touch", probe_path], timeout=5)
    if rc_t == 0 and os.path.exists(probe_path):
        try:
            os.remove(probe_path)
        except OSError:
            run_cmd(["lxc", "exec", LXC_NAME, "--", "rm", "-f", probe_path], timeout=3)
        add_check(results, "lxc:render_mount_rw", "PASS", f"Container writes to {RENDER_DIR} visible on host")
    else:
        add_check(results, "lxc:render_mount_rw", "FAIL", f"Container write to {RENDER_DIR} NOT visible on host ({err_t})")


def check_blender_mcp(results, run_smoke=False):
    _, ps_out, _ = run_cmd(["sh", "-c", "ps -eo pid,pcpu,pmem,etime,cmd | grep '/opt/blender/blender' | grep -v grep || true"], timeout=3)
    blender_procs = [l.strip() for l in ps_out.splitlines() if l.strip()]

    probe_code = """import bpy
prefs = bpy.context.preferences.addons["cycles"].preferences
prefs.compute_device_type = "CUDA"
prefs.get_devices()
devs = [(d.name, d.type, d.use) for d in prefs.devices]
print("DIAG_VER=" + bpy.app.version_string)
print("DIAG_DEVS=" + repr(devs))
"""
    try:
        res = blender_exec(probe_code, timeout=6.0)
        if res.get("status") != "success":
            add_check(results, "blender:mcp_9876", "FAIL", f":9876 returned error: {res}")
            return
        txt = (res.get("result") or {}).get("result", "")
        ver_m = re.search(r"DIAG_VER=(.+)", txt)
        dev_m = re.search(r"DIAG_DEVS=(.+)", txt)
        ver = ver_m.group(1).strip() if ver_m else "unknown"
        devs = dev_m.group(1).strip() if dev_m else "[]"
        has_cuda_gpu = "'CUDA'" in devs
        st = "PASS" if has_cuda_gpu else "FAIL"
        add_check(results, "blender:mcp_9876", st, f"Blender {ver} responsive | Cycles CUDA devices={devs}", {"version": ver, "devices": devs, "procs": blender_procs})
    except socket.timeout:
        busy_note = f" (Blender process active: {blender_procs[0][:90]})" if blender_procs else " (no Blender process found)"
        add_check(results, "blender:mcp_9876", "WARN" if blender_procs else "FAIL", f":9876 timed out — likely busy rendering or hung{busy_note}", {"procs": blender_procs})
        return
    except Exception as e:
        add_check(results, "blender:mcp_9876", "FAIL", f":9876 connection failed: {e}")
        return

    if run_smoke:
        smoke_path = os.path.join(RENDER_DIR, "_diag_smoke.png")
        smoke_code = f"""import bpy, time
t0 = time.time()
bpy.ops.wm.read_homefile(use_empty=True)
sc = bpy.context.scene
sc.render.engine = "CYCLES"
sc.cycles.device = "GPU"
prefs = bpy.context.preferences.addons["cycles"].preferences
prefs.compute_device_type = "CUDA"
prefs.get_devices()
for d in prefs.devices:
    d.use = True
sc.cycles.samples = 4
sc.cycles.use_denoising = True
sc.cycles.denoiser = "OPENIMAGEDENOISE"
sc.render.resolution_x = 320
sc.render.resolution_y = 180
bpy.ops.mesh.primitive_cube_add(location=(0, 0, 0))
cam = bpy.data.objects.new("DiagCam", bpy.data.cameras.new("DiagCam"))
sc.collection.objects.link(cam)
sc.camera = cam
cam.location = (4, -4, 3)
cam.rotation_euler = (1.1, 0, 0.78)
light = bpy.data.objects.new("DiagSun", bpy.data.lights.new("DiagSun", "SUN"))
sc.collection.objects.link(light)
sc.render.filepath = "{smoke_path}"
bpy.ops.render.render(write_still=True)
print(f"SMOKE_SEC={{time.time()-t0:.2f}}")
"""
        try:
            res = blender_exec(smoke_code, timeout=60.0)
            txt = (res.get("result") or {}).get("result", "")
            ok_file = os.path.exists(smoke_path)
            size_kb = round(os.path.getsize(smoke_path) / 1024, 1) if ok_file else 0
            if ok_file:
                os.remove(smoke_path)
            if res.get("status") == "success" and ok_file:
                sec_m = re.search(r"SMOKE_SEC=([0-9.]+)", txt)
                sec = sec_m.group(1) if sec_m else "?"
                add_check(results, "blender:cuda_smoke", "PASS", f"1-frame CUDA hybrid render succeeded in {sec}s ({size_kb} KB on host)")
            else:
                add_check(results, "blender:cuda_smoke", "FAIL", f"Smoke render failed: {res} | host_file={ok_file}")
        except Exception as e:
            add_check(results, "blender:cuda_smoke", "FAIL", f"Smoke render exception: {e}")


def check_render_dir(results):
    all_pngs = sorted(glob.glob(os.path.join(RENDER_DIR, "*.png")))
    frames = [f for f in all_pngs if re.match(r"frame_\d+\.png$", os.path.basename(f))]
    stray = [os.path.basename(f) for f in all_pngs if f not in frames]
    latest = os.path.basename(max(all_pngs, key=os.path.getmtime)) if all_pngs else "none"
    st = "WARN" if stray else "PASS"
    detail = f"{len(frames)} frame_*.png, {len(stray)} stray PNGs ({', '.join(stray) if stray else 'clean'}), latest={latest}"
    add_check(results, "renders:dir", st, detail, {"frame_count": len(frames), "stray": stray, "latest": latest})


def main():
    ap = argparse.ArgumentParser(description="Prometheus + Blender MCP Diagnostics")
    ap.add_argument("--port", type=int, default=None, help="Specific inference port to test (default: auto 8000-8003)")
    ap.add_argument("--smoke", action="store_true", help="Run a 1-frame CUDA GPU+CPU render smoke test via :9876")
    ap.add_argument("--json", action="store_true", help="Output structured JSON for Prometheus ingestion")
    args = ap.parse_args()

    results = []
    check_services(results)
    check_gpu_vram(results)
    check_inference(results, args.port)
    check_bridge_8088(results)
    check_lxc_and_mount(results)
    check_blender_mcp(results, run_smoke=args.smoke)
    check_render_dir(results)

    fails = sum(1 for r in results if r["status"] == "FAIL")
    warns = sum(1 for r in results if r["status"] == "WARN")
    overall = "FAIL" if fails else ("WARN" if warns else "PASS")

    if args.json:
        print(json.dumps({"timestamp": int(time.time()), "overall": overall, "fails": fails, "warns": warns, "checks": results}, indent=2))
    else:
        print(f"=== BMAS Prometheus / Blender MCP Diagnostics ({overall}) ===")
        for r in results:
            tag = f"[{r['status']:4s}]"
            print(f"{tag} {r['name']:24s} {r['detail']}")
        print(f"--- Summary: {len(results)-fails-warns} PASS, {warns} WARN, {fails} FAIL ---")

    sys.exit(2 if fails else (1 if warns else 0))


if __name__ == "__main__":
    main()
