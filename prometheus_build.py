#!/usr/bin/env python3
"""
Prometheus Auto-Healing Builder
Calls local Ollama (or OpenAI/vLLM endpoint), writes output with .bak backup,
validates syntax via prometheus_gate.py (or built-in node/python/bash checks),
and auto-retries with error feedback until PASS.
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
import urllib.request
from datetime import datetime
from pathlib import Path

GATE_PATH = Path("/home/jeff/bmas_ai/prometheus/prometheus_gate.py")



def discover_active_gpu_server():
    """Read-only poll of Prometheus's gpu_telemetry.py to find the active llama-server port."""
    sys.path.insert(0, "/home/jeff/bmas_ai/prometheus")
    try:
        import gpu_telemetry
        data = gpu_telemetry.collect_per_gpu_telemetry()
        gpus = data.get("gpus", data.values() if isinstance(data, dict) else [])
        for g in gpus:
            if not isinstance(g, dict):
                continue
            for proc in (g.get("sessions", []) + g.get("processes", [])):
                port = proc.get("port")
                if port:
                    model = proc.get("model") or proc.get("model_name") or "local-gpu-model"
                    return int(port), str(model)
    except Exception as e:
        print(f"[WARN] gpu_telemetry auto-discover failed: {e}")
    return None, None

def call_llm(api_type, url, model, messages, timeout=180):
    if api_type == "ollama":
        endpoint = url.rstrip("/") + "/api/chat"
        payload = {"model": model, "messages": messages, "stream": True}
        req = urllib.request.Request(
            endpoint,
            data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        chunks = []
        tokens = 0
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            for line in resp:
                if not line.strip():
                    continue
                obj = json.loads(line.decode("utf-8"))
                part = obj.get("message", {}).get("content", "")
                if part:
                    chunks.append(part)
                    tokens += 1
                    if tokens % 50 == 0:
                        print(f"  ... {tokens} chunks received", flush=True)
                if obj.get("done"):
                    break
        print(f"  [OK] Stream complete ({tokens} chunks)")
        return "".join(chunks)

    endpoint = url.rstrip("/") + "/v1/chat/completions"
    payload = {"model": model, "messages": messages, "temperature": 0.2, "stream": True}
    req = urllib.request.Request(
        endpoint,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    chunks = []
    tokens = 0
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        for raw_line in resp:
            line = raw_line.decode("utf-8", errors="replace").strip()
            if not line.startswith("data:"):
                continue
            body = line[5:].strip()
            if body == "[DONE]":
                break
            try:
                obj = json.loads(body)
                part = obj["choices"][0].get("delta", {}).get("content", "")
            except Exception:
                part = ""
            if part:
                chunks.append(part)
                tokens += 1
                if tokens % 50 == 0:
                    print(f"  ... {tokens} chunks received", flush=True)
    print(f"  [OK] Stream complete ({tokens} chunks)")
    return "".join(chunks)


def extract_code(raw_text, ext):
    blocks = re.findall(r"```(?:html|htm|javascript|js|python|py|go|bash|sh)?\s*\n([\s\S]*?)```", raw_text, re.IGNORECASE)
    if blocks:
        return max(blocks, key=len).strip() + "\n"
    if ext in (".html", ".htm") and "<html" in raw_text.lower():
        idx = raw_text.lower().find("<!doctype")
        if idx == -1:
            idx = raw_text.lower().find("<html")
        return raw_text[idx:].strip() + "\n"
    return raw_text.strip() + "\n"


def run_gate(out_path: Path):
    if GATE_PATH.exists():
        proc = subprocess.run(
            [sys.executable, str(GATE_PATH), str(out_path)],
            text=True, capture_output=True
        )
        return proc.returncode == 0, (proc.stdout + "\n" + proc.stderr).strip()

    # Built-in fallback gate if prometheus_gate.py is not installed yet
    ext = out_path.suffix.lower()
    text = out_path.read_text(encoding="utf-8", errors="replace")
    if ext in (".html", ".htm"):
        if "</html>" not in text.lower():
            return False, "Missing closing </html> tag (output was truncated)."
        scripts = [m.group(2) for m in re.finditer(r"<script\b([^>]*)>([\s\S]*?)</script>", text, re.I)
                   if not re.search(r"\bsrc\s*=", m.group(1), re.I) and m.group(2).strip()]
        if not scripts:
            return False, "No inline <script> block found."
        for i, body in enumerate(scripts, 1):
            with tempfile.NamedTemporaryFile("w", suffix=".js", delete=False, encoding="utf-8") as tf:
                tf.write(body)
                tmp = tf.name
            try:
                p = subprocess.run(["node", "--check", tmp], text=True, capture_output=True)
                if p.returncode != 0:
                    return False, f"Inline script #{i} syntax error:\n{p.stderr.strip()}"
            finally:
                os.unlink(tmp)
        return True, "[PASS] Built-in HTML/JS gate cleared."
    elif ext == ".py":
        try:
            ast.parse(text, filename=str(out_path))
            return True, "[PASS] Built-in Python AST gate cleared."
        except SyntaxError as e:
            return False, f"Python SyntaxError line {e.lineno}: {e.msg}"
    elif ext == ".js":
        p = subprocess.run(["node", "--check", str(out_path)], text=True, capture_output=True)
        return p.returncode == 0, (p.stderr.strip() or "[PASS] Built-in JS gate cleared.")
    elif ext == ".sh":
        p = subprocess.run(["bash", "-n", str(out_path)], text=True, capture_output=True)
        return p.returncode == 0, (p.stderr.strip() or "[PASS] Built-in Bash gate cleared.")
    return True, "[WARN] No gate for this extension; saved as-is."


def main():
    ap = argparse.ArgumentParser(description="Prometheus Auto-Healing Code Builder")
    ap.add_argument("--out", required=True, help="Output file path (e.g. /home/jeff/bmas_ai/prometheus/bullettrain_v2.html)")
    ap.add_argument("--prompt", required=True, help="What to build")
    ap.add_argument("--model", default="qwen2.5-coder:7b", help="Local model name (default: qwen2.5-coder:7b)")
    ap.add_argument("--url", default="http://127.0.0.1:11434", help="Ollama or vLLM base URL")
    ap.add_argument("--api", choices=["ollama", "openai"], default="ollama", help="API format: ollama or openai/vLLM")
    ap.add_argument("--retries", type=int, default=3, help="Max auto-heal attempts (default: 3)")
    ap.add_argument("--auto-gpu", action="store_true", help="Auto-poll active llama-server port via gpu_telemetry.py")
    args = ap.parse_args()

    if args.auto_gpu:
        port, gpu_model = discover_active_gpu_server()
        if not port:
            print("[ERR] No active llama-server found on GPU via gpu_telemetry.py")
            sys.exit(1)
        args.api = "openai"
        args.url = f"http://127.0.0.1:{port}"
        args.model = gpu_model
        print(f"[AUTO-GPU] Locked onto active GPU port {port} ({gpu_model})")

    out_path = Path(args.out)
    ext = out_path.suffix.lower()

    system_msg = (
        "You are Prometheus, an expert bare-metal graphics and systems engineer. "
        f"Return ONLY the complete, runnable {ext} file inside a single markdown code block. "
        "No explanations before or after. Never truncate closing tags or functions. "
        "For HTML/Three.js, include a live #status HUD element and try/catch guards so errors never cause a silent black screen."
    )

    messages = [
        {"role": "system", "content": system_msg},
        {"role": "user", "content": args.prompt},
    ]

    for attempt in range(1, args.retries + 1):
        print(f"\n[PROMETHEUS] Attempt {attempt}/{args.retries} -> {args.model} ({args.api})...")
        try:
            raw = call_llm(args.api, args.url, args.model, messages)
        except Exception as e:
            print(f"[ERR] LLM request failed: {e}")
            sys.exit(1)

        code = extract_code(raw, ext)

        if out_path.exists():
            bak = out_path.with_name(f"{out_path.name}.bak.{datetime.now().strftime('%Y%m%d_%H%M%S')}")
            shutil.copy2(out_path, bak)
            print(f"[OK] Backup saved: {bak.name}")

        out_path.write_text(code, encoding="utf-8")
        passed, report = run_gate(out_path)
        print(report)

        if passed:
            print(f"\n[SUCCESS] {out_path} passed verification on attempt {attempt}. Safe to Ctrl+F5.")
            sys.exit(0)

        print(f"[HEAL] Gate failed on attempt {attempt}. Feeding error trace back to {args.model}...")
        messages.append({"role": "assistant", "content": raw})
        messages.append({
            "role": "user",
            "content": (
                f"Your code failed automated syntax/compiler verification:\n\n{report}\n\n"
                f"Fix the error and return the COMPLETE, valid {ext} file inside a single code block."
            ),
        })

    print(f"\n[FAIL] Exhausted {args.retries} auto-heal attempts. Check {out_path} or switch to a larger model.")
    sys.exit(1)


if __name__ == "__main__":
    main()
