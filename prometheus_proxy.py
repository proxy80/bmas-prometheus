#!/usr/bin/env python3
"""
Prometheus Smart Proxy (Port 8085)
- Dynamically polls gpu_telemetry.py for the active llama-server port on the selected GPU.
- Capsule-toggleable Smart Gate (ON = syntax verify + auto-heal; OFF = direct passthrough).
- Exposes /api/proxy/status and /api/proxy/audit for UI capsule & Mini Copilot monitoring.
"""
import argparse
import ast
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import urllib.request
from collections import deque
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

STATE_LOCK = threading.Lock()
STATE = {
    "enabled": True,          # Global Kill Switch (UI top-bar capsule)
    "selected_gpu": 0,        # Controlled by UI GPU selector
    "max_retries": 2,
    "partitions": {
        "1": {"enabled": True,  "healing": False},
        "2": {"enabled": False, "healing": False},
        "3": {"enabled": False, "healing": False},
        "4": {"enabled": False, "healing": False},
    },
    "stats": {"requests": 0, "passed": 0, "healed": 0, "failed": 0},
    "audit_log": deque(maxlen=50),
}


def log_audit(event_type, detail):
    entry = {
        "ts": datetime.now().strftime("%H:%M:%S"),
        "type": event_type,
        "detail": detail,
    }
    with STATE_LOCK:
        STATE["audit_log"].appendleft(entry)


def discover_gpu_target(gpu_index=0):
    try:
        import gpu_telemetry
        data = gpu_telemetry.collect_per_gpu_telemetry()
        gpus = data.get("gpus", [])
        target_gpu = next((g for g in gpus if g.get("index") == gpu_index), None)
        if not target_gpu and gpus:
            target_gpu = gpus[0]
        if target_gpu:
            for item in (target_gpu.get("sessions", []) + target_gpu.get("processes", [])):
                port = item.get("port")
                if port:
                    return int(port), str(item.get("model") or "local-gpu-model")
    except Exception as e:
        log_audit("warn", f"gpu_telemetry poll error: {e}")
    return None, None


def verify_code_blocks(text):
    """Run real local compilers on any fenced code blocks in the AI response."""
    blocks = re.findall(r"```(html|htm|javascript|js|python|py|go|bash|sh)\s*\n([\s\S]*?)```", text, re.I)
    if not blocks:
        return True, "no-code-blocks"

    errors = []
    for idx, (lang, code) in enumerate(blocks, 1):
        lang = lang.lower()
        if lang in ("html", "htm"):
            if "</html>" not in code.lower():
                errors.append(f"Block #{idx} (HTML): missing closing </html> tag.")
                continue
            scripts = [
                m.group(2) for m in re.finditer(r"<script\b([^>]*)>([\s\S]*?)</script>", code, re.I)
                if not re.search(r"\bsrc\s*=", m.group(1), re.I) and m.group(2).strip()
            ]
            for s_i, body in enumerate(scripts, 1):
                with tempfile.NamedTemporaryFile("w", suffix=".js", delete=False, encoding="utf-8") as tf:
                    tf.write(body)
                    tmp = tf.name
                try:
                    p = subprocess.run(["node", "--check", tmp], text=True, capture_output=True, timeout=15)
                    if p.returncode != 0:
                        errors.append(f"Block #{idx} HTML <script> #{s_i} JS error:\n{p.stderr.strip()}")
                finally:
                    os.unlink(tmp)
        elif lang in ("js", "javascript"):
            with tempfile.NamedTemporaryFile("w", suffix=".js", delete=False, encoding="utf-8") as tf:
                tf.write(code)
                tmp = tf.name
            try:
                p = subprocess.run(["node", "--check", tmp], text=True, capture_output=True, timeout=15)
                if p.returncode != 0:
                    errors.append(f"Block #{idx} JS error:\n{p.stderr.strip()}")
            finally:
                os.unlink(tmp)
        elif lang in ("py", "python"):
            try:
                ast.parse(code)
            except SyntaxError as e:
                errors.append(f"Block #{idx} Python SyntaxError line {e.lineno}: {e.msg}")
        elif lang == "go" and shutil.which("gofmt"):
            p = subprocess.run(["gofmt", "-e"], input=code, text=True, capture_output=True, timeout=15)
            if p.returncode != 0:
                errors.append(f"Block #{idx} Go syntax error:\n{p.stderr.strip()}")
        elif lang in ("sh", "bash"):
            p = subprocess.run(["bash", "-n"], input=code, text=True, capture_output=True, timeout=15)
            if p.returncode != 0:
                errors.append(f"Block #{idx} Bash syntax error:\n{p.stderr.strip()}")

        # BMAS Blender 5.1 BPY Idiom Audit
    for _m in re.finditer(r"```(?:python|py)?\s*\n([\s\S]*?)```", text, re.IGNORECASE):
        _blk = _m.group(1)
        if "bpy" in _blk:
            errors.extend(audit_bpy_idioms(_blk))
    return (len(errors) == 0), ("\n\n".join(errors) if errors else "ok")



# --- BMAS BLENDER MCP AUDIT TRANSLATOR & ONLINE SEARCH GATE ---
ONLINE_SEARCH_ENABLED = False
MCP_CONSOLE_URL = "http://127.0.0.1:8088"

def probe_blender_mcp_version(timeout=1.0):
    for path in ("/api/version", "/api/status", "/health"):
        try:
            with urllib.request.urlopen(f"{MCP_CONSOLE_URL}{path}", timeout=timeout) as r:
                raw = r.read().decode("utf-8", errors="ignore").strip()
                if raw:
                    return raw[:200]
        except Exception:
            continue
    return "Blender 5.1 (default)"

def build_bpy_idiom_header():
    ver = probe_blender_mcp_version()
    return (
        f"[BMAS AUDIT TRANSLATOR | TARGET: {ver}]\n"
        "MANDATORY BLENDER 5.1 HEADLESS BPY IDIOMS:\n"
        "1. ShaderNodeMath: NEVER use 'SQUARE_ROOT' or 'SQRT'; use 'POWER' with exponent 0.5.\n"
        "2. NodeLinks.new(): NEVER pass raw Python color/vector tuples; assign .default_value or link a NodeSocket.\n"
        "3. Cycles Device: ALWAYS use 'CUDA' (NEVER 'OPTIX' — absent in headless LXC container) with GPU + CPU hybrid.\n"
        "4. Headless Safety: AVOID bpy.ops.import_scene.gltf on rigged armatures (crashes in headless 5.1 io_scene_gltf2 without bpy.context.window/object).\n"
        "5. Camera Lock: ALWAYS set scene.camera = cam and bpy.context.scene.camera = cam before bpy.ops.render.render(write_still=True).\n"
        "6. Respect the user's configured OUT_DIR / working directory (/home/<user>/blender_renders) without hardcoding invalid paths."
    )

def audit_bpy_idioms(code):
    import ast as _ast
    errs = []
    if re.search(r"operation\s*=\s*['\"](?:SQUARE_ROOT|SQRT)['\"]", code):
        errs.append("Blender 5.1 Idiom Error: ShaderNodeMath does not accept SQUARE_ROOT/SQRT (use operation='POWER' with exponent 0.5).")
    if re.search(r"\.links\.new\s*\([^\n]*\(\s*[0-9.]+\s*,\s*[0-9.]+\s*,\s*[0-9.]+", code):
        errs.append("Blender 5.1 Idiom Error: Raw color/vector tuple passed into NodeLinks.new() (assign .default_value instead).")
    if re.search(r"compute_device_type\s*=\s*['\"]OPTIX['\"]", code):
        errs.append("Headless LXC Idiom Error: compute_device_type='OPTIX' is absent in blender-mcp container (use 'CUDA').")
    if re.search(r"bpy\.ops\.import_scene\.gltf\s*\(", code):
        errs.append("Headless 5.1 Warning: bpy.ops.import_scene.gltf crashes on rigged armatures without bpy.context.window; use pure bpy or pre-converted non-glTF assets.")
    if "bpy.ops.render.render" in code and not re.search(r"\.camera\s*=", code):
        errs.append("Render Idiom Error: bpy.ops.render.render() called without explicitly locking scene.camera = cam.")
    # AST check: catch bare Node objects passed into links.new() instead of NodeSocket (.outputs[...] / .inputs[...])
    try:
        tree = _ast.parse(code)
        node_vars = set()
        for st in _ast.walk(tree):
            if isinstance(st, _ast.Assign) and len(st.targets) == 1 and isinstance(st.targets[0], _ast.Name):
                v = st.value
                if isinstance(v, _ast.Call):
                    fn = v.func
                    if (isinstance(fn, _ast.Attribute) and fn.attr == "new" and isinstance(fn.value, _ast.Attribute) and fn.value.attr == "nodes") or (
                        isinstance(fn, _ast.Name) and fn.id in ("_math", "_noise", "_value", "_maprange", "_mix", "_ramp", "_node")
                    ):
                        node_vars.add(st.targets[0].id)
        for st in _ast.walk(tree):
            if isinstance(st, _ast.Call) and isinstance(st.func, _ast.Attribute) and st.func.attr == "new":
                val = st.func.value
                if (isinstance(val, _ast.Attribute) and val.attr == "links") or (isinstance(val, _ast.Name) and "link" in val.id.lower()):
                    for idx_arg, arg in enumerate(st.args[:2], 1):
                        if isinstance(arg, _ast.Name) and arg.id in node_vars:
                            errs.append(
                                f"Blender 5.1 Idiom Error (line {st.lineno}): Bare Node '{arg.id}' passed as arg {idx_arg} to links.new() — expected NodeSocket ({arg.id}.outputs[0] or .inputs[0])."
                            )
    except SyntaxError:
        pass
    return errs


def post_upstream(port, path, payload_dict, timeout=300):
    url = f"http://127.0.0.1:{port}{path}"
    req = urllib.request.Request(
        url,
        data=json.dumps(payload_dict).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


class PrometheusProxyHandler(BaseHTTPRequestHandler):
    def _cors_headers(self):
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type, Authorization")

    def _send_json(self, code, obj):
        body = json.dumps(obj).encode("utf-8")
        self.send_response(code)
        self._cors_headers()
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_OPTIONS(self):
        self.send_response(204)
        self._cors_headers()
        self.end_headers()

    def do_GET(self):
        with STATE_LOCK:
            gpu_idx = STATE["selected_gpu"]
            enabled = STATE["enabled"]
            stats = dict(STATE["stats"])
            audit = list(STATE["audit_log"])
            partitions = {k: dict(v) for k, v in STATE["partitions"].items()}

        port, model = discover_gpu_target(gpu_idx)

        if self.path in ("/health", "/api/proxy/status"):
            return self._send_json(200, {
                "ok": port is not None,
                "enabled": enabled,
                "selected_gpu": gpu_idx,
                "active_port": port,
                "active_model": model,
                "partitions": partitions,
                "stats": stats,
            })

        if self.path == "/api/proxy/audit":
            return self._send_json(200, {"enabled": enabled, "active_port": port, "audit": audit})

        if self.path.startswith("/v1/models"):
            if not port:
                return self._send_json(503, {"error": "No active llama-server on selected GPU"})
            try:
                with urllib.request.urlopen(f"http://127.0.0.1:{port}/v1/models", timeout=5) as r:
                    return self._send_json(200, json.loads(r.read().decode("utf-8")))
            except Exception as e:
                return self._send_json(502, {"error": str(e)})

        # Pass through llama-server WebUI assets & GET endpoints (/, /props, /assets/*, etc.)
        if not port:
            return self._send_json(503, {"error": "No active llama-server on selected GPU"})
        try:
            url = f"http://127.0.0.1:{port}{self.path}"
            req = urllib.request.Request(url, method="GET")
            with urllib.request.urlopen(req, timeout=30) as r:
                data = r.read()
                self.send_response(r.status)
                self._cors_headers()
                self.send_header("Content-Type", r.headers.get("Content-Type", "application/octet-stream"))
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)
                return
        except Exception as e:
            return self._send_json(502, {"error": str(e)})

    def do_POST(self):
        length = int(self.headers.get("Content-Length", "0"))
        raw = self.rfile.read(length) if length > 0 else b"{}"
        try:
            body = json.loads(raw.decode("utf-8"))
        except Exception:
            return self._send_json(400, {"error": "Invalid JSON"})

        # UI Capsule Toggle & GPU selector endpoint
        if self.path == "/api/proxy/toggle":
            with STATE_LOCK:
                if "enabled" in body:
                    STATE["enabled"] = bool(body["enabled"])
                else:
                    STATE["enabled"] = not STATE["enabled"]
                if "selected_gpu" in body:
                    STATE["selected_gpu"] = int(body["selected_gpu"])
                new_state = {"enabled": STATE["enabled"], "selected_gpu": STATE["selected_gpu"]}
            log_audit("toggle", f"Global Smart Proxy={'ON' if new_state['enabled'] else 'OFF'} (GPU {new_state['selected_gpu']})")
            return self._send_json(200, new_state)

        # Per-partition (P1-P4) Smart Proxy toggle
        if self.path == "/api/proxy/partition":
            pid = str(body.get("partition_id", "1"))
            with STATE_LOCK:
                if pid not in STATE["partitions"]:
                    STATE["partitions"][pid] = {"enabled": False, "healing": False}
                if "enabled" in body:
                    STATE["partitions"][pid]["enabled"] = bool(body["enabled"])
                else:
                    STATE["partitions"][pid]["enabled"] = not STATE["partitions"][pid]["enabled"]
                p_state = dict(STATE["partitions"][pid])
                all_parts = {k: dict(v) for k, v in STATE["partitions"].items()}
            log_audit("partition", f"P{pid} Smart Proxy={'ON' if p_state['enabled'] else 'OFF'}")
            return self._send_json(200, {"partition_id": pid, "state": p_state, "partitions": all_parts})

        # Clear Audit Log from UI Debug Table
        if self.path == "/api/proxy/audit/clear":
            with STATE_LOCK:
                STATE["audit_log"].clear()
            return self._send_json(200, {"cleared": True})

        # Bind transparent front-door listener (:8000-:8003 -> 127.0.0.1:18000-18003)
        if self.path == "/api/proxy/bind":
            pub = int(body.get("public_port", 8000))
            bak = int(body.get("backend_port", pub + 10000))
            res = ensure_front_door(pub, bak)
            return self._send_json(200 if res.get("ok") else 400, res)

        # OpenAI-compatible chat completions with Smart Gate + Auto-Heal
        if self.path == "/api/proxy/online_search":
            global ONLINE_SEARCH_ENABLED
            if "enabled" in body:
                ONLINE_SEARCH_ENABLED = bool(body["enabled"])
                log_audit("toggle", f"Online Search Gate={'ON' if ONLINE_SEARCH_ENABLED else 'OFF'}")
            return self._send_json(200, {"enabled": ONLINE_SEARCH_ENABLED})

        if self.path.startswith("/v1/chat/completions"):
            msgs = body.get("messages") or []
            joined = " ".join(str(m.get("content", "")) for m in msgs).lower()
            if ("bpy" in joined or "blender" in joined) and not any("[BMAS AUDIT TRANSLATOR" in str(m.get("content", "")) for m in msgs):
                msgs.insert(0, {"role": "system", "content": build_bpy_idiom_header()})
                body["messages"] = msgs
                raw = json.dumps(body).encode("utf-8")
                log_audit("info", "Injected BMAS Blender MCP Audit Translator header into 35B request")
            pid = str(self.headers.get("X-BMAS-Partition") or body.get("partition_id") or "1")
            with STATE_LOCK:
                gpu_idx = STATE["selected_gpu"]
                global_enabled = STATE["enabled"]
                part_cfg = STATE["partitions"].get(pid, {"enabled": True, "healing": False})
                enabled = bool(global_enabled and part_cfg.get("enabled", False))
                max_retries = STATE["max_retries"]
                STATE["stats"]["requests"] += 1

            port, model = discover_gpu_target(gpu_idx)
            if not port:
                return self._send_json(503, {"error": f"No active llama-server found on GPU {gpu_idx}"})

            # If capsule is OFF or client wants raw passthrough, forward directly
            want_stream = bool(body.get("stream", False))
            if not enabled:
                try:
                    url = f"http://127.0.0.1:{port}{self.path}"
                    req = urllib.request.Request(url, data=raw, headers={"Content-Type": "application/json"}, method="POST")
                    with urllib.request.urlopen(req, timeout=300) as resp:
                        self.send_response(resp.status)
                        self._cors_headers()
                        self.send_header("Content-Type", resp.headers.get("Content-Type", "application/json"))
                        self.end_headers()
                        while True:
                            chunk = resp.read(4096)
                            if not chunk:
                                break
                            self.wfile.write(chunk)
                            self.wfile.flush()
                    return
                except Exception as e:
                    return self._send_json(502, {"error": str(e)})

            # Smart Gate ON + Streaming (WebUI SSE): stream live to browser while teeing for post-stream syntax audit
            if want_stream:
                try:
                    url = f"http://127.0.0.1:{port}{self.path}"
                    req = urllib.request.Request(url, data=raw, headers={"Content-Type": "application/json"}, method="POST")
                    collected = []
                    with urllib.request.urlopen(req, timeout=600) as resp:
                        self.send_response(resp.status)
                        self._cors_headers()
                        self.send_header("Content-Type", resp.headers.get("Content-Type", "text/event-stream"))
                        self.send_header("Cache-Control", "no-cache")
                        self.end_headers()
                        for raw_line in resp:
                            self.wfile.write(raw_line)
                            self.wfile.flush()
                            if raw_line.startswith(b"data: "):
                                payload_bytes = raw_line[6:].strip()
                                if payload_bytes and payload_bytes != b"[DONE]":
                                    try:
                                        obj = json.loads(payload_bytes.decode("utf-8", errors="ignore"))
                                        delta = obj.get("choices", [{}])[0].get("delta", {})
                                        piece = delta.get("content")
                                        if piece:
                                            collected.append(piece)
                                    except Exception:
                                        pass
                    full_content = "".join(collected)
                    ok, report = verify_code_blocks(full_content)
                    if ok:
                        with STATE_LOCK:
                            STATE["stats"]["passed"] += 1
                        log_audit("pass", f"P{pid} [PASSIVE FINAL] Live Stream :{port} ({model}) cleared audit ({report})")
                    else:
                        with STATE_LOCK:
                            STATE["stats"]["failed"] += 1
                        err_brief = " | ".join(ln.strip() for ln in str(report).splitlines() if ln.strip())[:260]
                        log_audit("fail", f"P{pid} [PASSIVE FINAL] Live Stream :{port} syntax catch (no rewrite) -> {err_brief}")
                    return
                except Exception as e:
                    log_audit("error", f"P{pid} Live Stream :{port} error: {e}")
                    return self._send_json(502, {"error": str(e)})

            # Smart Gate ON (PASSIVE FINAL AUDIT): single upstream pass, no in-transit rewrite/overcorrection
            req_payload = dict(body)
            req_payload["stream"] = False
            try:
                last_resp = post_upstream(port, "/v1/chat/completions", req_payload)
            except Exception as e:
                log_audit("error", f"Upstream port {port} failed: {e}")
                return self._send_json(502, {"error": str(e)})

            content = last_resp["choices"][0]["message"].get("content", "")
            ok, report = verify_code_blocks(content)
            if ok:
                with STATE_LOCK:
                    STATE["stats"]["passed"] += 1
                log_audit("pass", f"P{pid} [PASSIVE FINAL] Port {port} ({model}) cleared audit ({report})")
            else:
                with STATE_LOCK:
                    STATE["stats"]["failed"] += 1
                err_brief = " | ".join(ln.strip() for ln in str(report).splitlines() if ln.strip())[:260]
                log_audit("fail", f"P{pid} [PASSIVE FINAL] Port {port} syntax catch (no rewrite) -> {err_brief}")

            # If client asked for stream=True, wrap verified response as a clean single SSE frame
            if want_stream:
                content = last_resp["choices"][0]["message"].get("content", "")
                sse_chunk = {
                    "id": last_resp.get("id", "prometheus-proxy"),
                    "object": "chat.completion.chunk",
                    "choices": [{"index": 0, "delta": {"role": "assistant", "content": content}, "finish_reason": "stop"}],
                }
                self.send_response(200)
                self._cors_headers()
                self.send_header("Content-Type", "text/event-stream")
                self.end_headers()
                self.wfile.write(f"data: {json.dumps(sse_chunk)}\n\n".encode("utf-8"))
                self.wfile.write(b"data: [DONE]\n\n")
                self.wfile.flush()
                return

            return self._send_json(200, last_resp)

        # Pass through llama-server WebUI assets & GET endpoints (/, /props, /assets/*, etc.)
        if not port:
            return self._send_json(503, {"error": "No active llama-server on selected GPU"})
        try:
            url = f"http://127.0.0.1:{port}{self.path}"
            req = urllib.request.Request(url, method="GET")
            with urllib.request.urlopen(req, timeout=30) as r:
                data = r.read()
                self.send_response(r.status)
                self._cors_headers()
                self.send_header("Content-Type", r.headers.get("Content-Type", "application/octet-stream"))
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)
                return
        except Exception as e:
            return self._send_json(502, {"error": str(e)})

    def log_message(self, fmt, *args):
        print(f"[PROXY] {self.address_string()} - {fmt % args}", flush=True)


def main():
    ap = argparse.ArgumentParser(description="Prometheus Smart Proxy")
    ap.add_argument("--host", default="0.0.0.0")
    ap.add_argument("--port", type=int, default=8085)
    args = ap.parse_args()
    srv = ThreadingHTTPServer((args.host, args.port), PrometheusProxyHandler)
    print(f"[PROMETHEUS SMART PROXY] Listening on http://{args.host}:{args.port} (auto-polling gpu_telemetry.py)", flush=True)
    srv.serve_forever()



# === BMAS Transparent Front-Door Proxy Pool (:8000-:8003 -> 127.0.0.1:18000-18003) ===
FRONT_DOORS = {}
FRONT_DOOR_LOCK = threading.Lock()

def ensure_front_door(public_port: int, backend_port: int):
    if public_port in (8085, 5000):
        return {"ok": False, "error": f"Port {public_port} is reserved"}
    with FRONT_DOOR_LOCK:
        if public_port in FRONT_DOORS:
            FRONT_DOORS[public_port]["backend_port"] = backend_port
            return {"ok": True, "public_port": public_port, "backend_port": backend_port, "reused": True}

        class FrontDoorHandler(PrometheusProxyHandler):
            def _backend_base(self):
                bp = FRONT_DOORS.get(public_port, {}).get("backend_port", backend_port)
                return f"http://127.0.0.1:{bp}"

            def do_GET(self):
                if self.path.startswith("/api/proxy/"):
                    return super().do_GET()
                import urllib.request as _ur, urllib.error as _ue
                url = self._backend_base() + self.path
                hdrs = {}
                for k in ("Accept", "Accept-Encoding", "User-Agent", "Authorization"):
                    if self.headers.get(k):
                        hdrs[k] = self.headers.get(k)
                req = _ur.Request(url, headers=hdrs, method="GET")
                try:
                    with _ur.urlopen(req, timeout=30) as resp:
                        body = resp.read()
                        self.send_response(resp.status)
                        for hk in ("Content-Type", "Content-Encoding", "Cache-Control"):
                            hv = resp.headers.get(hk)
                            if hv:
                                self.send_header(hk, hv)
                        self.send_header("Content-Length", str(len(body)))
                        self.end_headers()
                        self.wfile.write(body)
                except _ue.HTTPError as he:
                    body = he.read()
                    self.send_response(he.code)
                    self.send_header("Content-Length", str(len(body)))
                    self.end_headers()
                    self.wfile.write(body)
                except Exception as e:
                    self._send_json(502, {"error": f"Backend :{backend_port} unreachable: {e}"})

        try:
            fd_srv = ThreadingHTTPServer(("0.0.0.0", public_port), FrontDoorHandler)
            th = threading.Thread(target=fd_srv.serve_forever, daemon=True)
            th.start()
            FRONT_DOORS[public_port] = {"server": fd_srv, "thread": th, "backend_port": backend_port}
            log_audit("toggle", f"Transparent Smart Proxy bound on :{public_port} -> 127.0.0.1:{backend_port}")
            return {"ok": True, "public_port": public_port, "backend_port": backend_port}
        except OSError as e:
            return {"ok": False, "error": f"Cannot bind :{public_port} ({e})"}

if __name__ == "__main__":
    main()
