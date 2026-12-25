import os
import base64
import json
import re
import subprocess
import time
import urllib.request
from pathlib import Path

TIERS = {
    "off":    {"label": "Single-Shot (Off)",       "loops": 1,  "min_gpus": 0, "min_vram_gb": 0},
    "lite":   {"label": "Persistent Lite (2x)",    "loops": 2,  "min_gpus": 1, "min_vram_gb": 7.5},
    "medium": {"label": "Persistent Medium (5x)",  "loops": 5,  "min_gpus": 2, "min_vram_gb": 24.0, "or_vram": True},
    "full":   {"label": "Persistent Full (12x)",   "loops": 12, "min_gpus": 4, "min_vram_gb": 64.0},
}

VLM_MODEL = "lfm3-vl:latest"
OLLAMA_CHAT_URL = "http://127.0.0.1:11434/api/chat"
PROMETHEUS_URL = "http://127.0.0.1:5000"
RENDER_DIR = Path(os.environ.get("BMAS_RENDER_DIR") or (Path(os.environ.get("PROMETHEUS_HOME") or os.environ.get("BMAS_HOME") or Path(__file__).resolve().parent) / "renders"))


def get_gpu_inventory():
    try:
        out = subprocess.check_output(
            ["nvidia-smi", "--query-gpu=index,name,memory.total,memory.free", "--format=csv,noheader,nounits"],
            text=True, timeout=5
        )
        gpus = []
        for line in out.strip().splitlines():
            parts = [p.strip() for p in line.split(",")]
            if len(parts) >= 4:
                gpus.append({
                    "index": int(parts[0]),
                    "name": parts[1],
                    "total_mb": float(parts[2]),
                    "free_mb": float(parts[3]),
                })
        return gpus
    except Exception:
        return []


def get_prometheus_partitions():
    """Query Prometheus Partition Manager if reachable; return None otherwise."""
    for path in ("/api/partitions", "/api/gpu_partitions", "/api/status"):
        try:
            req = urllib.request.Request(f"{PROMETHEUS_URL}{path}", method="GET")
            with urllib.request.urlopen(req, timeout=2) as resp:
                if resp.status == 200:
                    data = json.loads(resp.read().decode("utf-8", errors="ignore"))
                    if isinstance(data, dict):
                        return data
        except Exception:
            continue
    return None


def plan_gpu_topology(selected_render_gpus=None):
    """Auto-plan inference, vision (lfm3-vl), and Cycles GPU roles from live topology."""
    gpus = get_gpu_inventory()
    indices = [g["index"] for g in gpus]
    count = len(indices)
    prom_state = get_prometheus_partitions()

    if count <= 1:
        gpu0 = indices[0] if indices else 0
        return {
            "mode": "single_gpu_swap",
            "gpu_count": count,
            "inference_gpus": [gpu0],
            "vlm_gpu": None,
            "vlm_num_gpu": 0,
            "vlm_keep_alive": 0,
            "render_gpus": selected_render_gpus or [gpu0],
            "eviction_required": True,
            "prometheus_detected": bool(prom_state),
            "advisory": "Single GPU detected: using one-foot-at-a-time VRAM swap and CPU-only lfm3-vl.",
        }

    if count == 2:
        inf_gpus = [indices[0]]
        ren_gpus = selected_render_gpus or [indices[1]]
        gpu0_gb = gpus[0]["total_mb"] / 1024.0
        vlm_on_gpu = gpu0_gb >= 16.0
        vlm_gpu = indices[0] if vlm_on_gpu else None
        overlap = bool(set(inf_gpus) & set(ren_gpus))
        return {
            "mode": "dual_gpu_split",
            "gpu_count": count,
            "inference_gpus": inf_gpus,
            "vlm_gpu": vlm_gpu,
            "vlm_num_gpu": -1 if vlm_on_gpu else 0,
            "vlm_keep_alive": "5m" if vlm_on_gpu else 0,
            "render_gpus": ren_gpus,
            "eviction_required": overlap,
            "prometheus_detected": bool(prom_state),
            "advisory": f"2 GPUs detected: inference on GPU {inf_gpus}, Cycles on GPU {ren_gpus} (eviction={'ON' if overlap else 'OFF'}).",
        }

    if count <= 4:
        inf_gpus = [indices[0]]
        vlm_gpu = indices[1]
        ren_gpus = selected_render_gpus or indices[2:]
    else:
        inf_gpus = indices[:2]
        vlm_gpu = indices[2]
        ren_gpus = selected_render_gpus or indices[3:]

    reserved = set(inf_gpus) | {vlm_gpu}
    overlap = bool(reserved & set(ren_gpus))
    return {
        "mode": "multi_gpu_dedicated",
        "gpu_count": count,
        "inference_gpus": inf_gpus,
        "vlm_gpu": vlm_gpu,
        "vlm_num_gpu": -1,
        "vlm_keep_alive": "5m",
        "render_gpus": ren_gpus,
        "eviction_required": overlap,
        "prometheus_detected": bool(prom_state),
        "advisory": (
            f"{count} GPUs detected: llama-server on GPU {inf_gpus}, dedicated lfm3-vl on GPU {vlm_gpu}, "
            f"Cycles on GPU {ren_gpus} (eviction={'ON' if overlap else 'OFF'})."
        ),
    }


def evaluate_guardrail():
    gpus = get_gpu_inventory()
    count = len(gpus)
    total_gb = round(sum(g["total_mb"] for g in gpus) / 1024.0, 1)
    max_single_gb = round(max((g["total_mb"] for g in gpus), default=0.0) / 1024.0, 1)
    gpu_summary = f"{count}x {gpus[0]['name']} ({total_gb} GB total VRAM)" if count else "No NVIDIA GPU detected"

    tiers_status = {}
    for key, spec in TIERS.items():
        if key == "off":
            allowed, reason = True, "Standard single-shot execution."
        elif spec.get("or_vram"):
            allowed = (count >= spec["min_gpus"]) or (max_single_gb >= spec["min_vram_gb"])
            reason = (
                f"Enabled ({gpu_summary})." if allowed
                else f"LOCKED: Requires >= {spec['min_gpus']} GPUs or >= {spec['min_vram_gb']:.0f} GB VRAM to keep inference resident during Cycles drafts. Detected: {gpu_summary}."
            )
        else:
            allowed = (count >= spec["min_gpus"]) and (total_gb >= spec["min_vram_gb"])
            reason = (
                f"Enabled ({gpu_summary})." if allowed
                else f"LOCKED: Requires >= {spec['min_gpus']} GPUs and >= {spec['min_vram_gb']:.0f} GB total VRAM. Detected: {gpu_summary}."
            )
        tiers_status[key] = {
            "label": spec["label"],
            "loops": spec["loops"],
            "allowed": allowed,
            "reason": reason,
        }

    return {
        "gpu_count": count,
        "total_vram_gb": total_gb,
        "gpu_summary": gpu_summary,
        "tiers": tiers_status,
        "topology": plan_gpu_topology(),
    }


def ai_guardrail_advisory(requested_tier, guardrail_state, llm_url, model):
    info = guardrail_state["tiers"].get(requested_tier, {})
    fallback = info.get("reason", f"Tier '{requested_tier}' is not supported on this hardware.")
    if info.get("allowed", False):
        return fallback
    try:
        body = {
            "model": model,
            "stream": False,
            "temperature": 0.2,
            "max_tokens": 140,
            "chat_template_kwargs": {"enable_thinking": False},
            "messages": [
                {"role": "system", "content": (
                    "You are the BMAS HPC Hardware Guardrail AI. In 2 crisp, professional sentences, "
                    "advise the customer why the requested Persistent Mode tier is blocked on their current GPU hardware "
                    "and recommend the highest allowed tier."
                )},
                {"role": "user", "content": json.dumps({
                    "requested_tier": requested_tier,
                    "hardware": guardrail_state["gpu_summary"],
                    "reason": fallback,
                })},
            ],
        }
        req = urllib.request.Request(
            llm_url, data=json.dumps(body).encode("utf-8"),
            headers={"Content-Type": "application/json"}, method="POST"
        )
        with urllib.request.urlopen(req, timeout=15) as resp:
            data = json.loads(resp.read().decode("utf-8", errors="ignore"))
        msg = (((data.get("choices") or [{}])[0].get("message") or {}).get("content") or "").strip()
        return msg or fallback
    except Exception:
        return fallback


AUDIT_SNIPPET = """
# ── BMAS PERSISTENT SCENE-GRAPH & EXPOSURE AUDIT ──
import json as _bjson, bpy as _bbpy
from mathutils import Vector as _bVec
_audit = {"objects": [], "occluders": [], "exposure": {}}
_sc = _bbpy.context.scene
_cam = _sc.camera
if _cam:
    _cpos = _cam.matrix_world.translation
    _tgt = _bVec((0.0, 0.0, 0.65))
    _dir = (_tgt - _cpos).normalized()
    _dist = (_tgt - _cpos).length
    _deps = _bbpy.context.evaluated_depsgraph_get()
    _hit, _loc, _norm, _idx, _obj, _mat = _sc.ray_cast(_deps, _cpos + _dir * 0.2, _dir, distance=max(0.1, _dist - 0.5))
    if _hit and _obj:
        _audit["occluders"].append({"name": _obj.name, "dist_from_cam": round((_loc - _cpos).length, 2)})
for _o in _sc.objects:
    if _o.type == 'MESH':
        _audit["objects"].append({"name": _o.name, "loc": [round(v, 2) for v in _o.location], "dim": [round(v, 2) for v in _o.dimensions]})
print("BMAS_AUDIT_JSON:" + _bjson.dumps(_audit)[:4000])
"""


def _capture_audit_jpeg():
    """Find the newest rendered frame PNG or MP4 and downscale to 512px JPEG."""
    out_jpg = Path("/tmp/bmas_persist_vlm.jpg")
    candidates = []
    if RENDER_DIR.exists():
        for pattern in ("frame_*.png", "render_*.mp4"):
            candidates.extend(RENDER_DIR.glob(pattern))
    if not candidates:
        return None
    latest = max(candidates, key=lambda p: p.stat().st_mtime)
    cmd = ["ffmpeg", "-y", "-i", str(latest), "-vframes", "1", "-vf", "scale=512:-1", str(out_jpg)]
    try:
        subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=15, check=True)
        return out_jpg if out_jpg.exists() else None
    except Exception:
        return None


def _visual_audit_lfm3(user_prompt, topology=None):
    """Run topology-aware lfm3-vl visual inspection (CPU on 1-GPU, dedicated GPU on multi-GPU)."""
    jpg_path = _capture_audit_jpeg()
    if not jpg_path:
        return "VISUAL AUDIT UNAVAILABLE: no rendered frame found."
    topo = topology or plan_gpu_topology()
    try:
        b64 = base64.b64encode(jpg_path.read_bytes()).decode("ascii")
        payload = {
            "model": VLM_MODEL,
            "stream": False,
            "think": False,
            "keep_alive": topo.get("vlm_keep_alive", 0),
            "options": {
                "num_gpu": topo.get("vlm_num_gpu", 0),
                "num_predict": 256,
                "temperature": 0.1,
            },
            "messages": [{
                "role": "user",
                "content": (
                    f"Strictly inspect this 3D render against the requested scene: {user_prompt[:600]}\n"
                    "Describe what is actually visible. Explicitly flag any deformed/flat/unnatural shapes, "
                    "oversized or undersized proportions, floating/detached parts, bad camera framing, or missing subjects."
                ),
                "images": [b64],
            }],
        }
        req = urllib.request.Request(
            OLLAMA_CHAT_URL,
            data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=90) as resp:
            res = json.loads(resp.read().decode("utf-8", errors="ignore"))
        content = ((res.get("message") or {}).get("content") or "").strip()
        return content or "VISUAL AUDIT EMPTY."
    except Exception as exc:
        return f"VISUAL AUDIT ERROR: {exc}"


def _format_attempt_history(attempt_history):
    if not attempt_history:
        return "None (first pass)."
    lines = []
    for idx, entry in enumerate(attempt_history[-6:], start=1):
        issues = "; ".join(entry.get("issues") or [])[:240]
        summary = (entry.get("patch_summary") or "no patch applied")[:180]
        lines.append(f"Pass {idx}: issues=[{issues}] | tried=[{summary}]")
    return "\n".join(lines)


def critique_and_patch(code, user_prompt, audit_json_str, llm_url, model, attempt_history=None):
    topo = plan_gpu_topology()
    visual_report = _visual_audit_lfm3(user_prompt, topology=topo)
    code_window = code[-18000:] if len(code) > 18000 else code
    history_block = _format_attempt_history(attempt_history)

    body = {
        "model": model,
        "stream": False,
        "temperature": 0.15,
        "max_tokens": 1536,
        "repeat_penalty": 1.05,
        "chat_template_kwargs": {"enable_thinking": False},
        "messages": [
            {"role": "system", "content": (
                "You are the BMAS Persistent Mode Visual & Scene-Graph Director for Blender 5.1. "
                "Inspect BOTH the lfm3-vl VISUAL AUDIT of the rendered image and the SCENE AUDIT against the user's prompt. "
                "Review PRIOR ATTEMPTS so you never repeat a failed fix. "
                "If the visual audit reports deformed geometry, wrong proportions, oversized/flat objects, bad framing, "
                "occlusion, or missing key subjects, you MUST fail the scene and return ONLY valid JSON: "
                "{\"pass\": false, \"issues\": [\"...\"], \"patch_summary\": \"1-line summary\", "
                "\"old\": \"exact verbatim lines from CURRENT BPY SCRIPT\", \"new\": \"fixed lines\"}. "
                "Only return {\"pass\": true, \"issues\": [], \"patch_summary\": \"\", \"old\": \"\", \"new\": \"\"} "
                "if the render looks clean and matches the prompt."
            )},
            {"role": "user", "content": (
                f"USER PROMPT:\n{user_prompt[:1200]}\n\n"
                f"PRIOR ATTEMPTS:\n{history_block}\n\n"
                f"VISUAL AUDIT (lfm3-vl):\n{visual_report[:1500]}\n\n"
                f"SCENE AUDIT:\n{audit_json_str[:2500]}\n\n"
                f"CURRENT BPY SCRIPT (GEOMETRY/CAMERA SECTION):\n```python\n{code_window}\n```"
            )},
        ],
    }
    req = urllib.request.Request(
        llm_url, data=json.dumps(body).encode("utf-8"),
        headers={"Content-Type": "application/json"}, method="POST"
    )
    with urllib.request.urlopen(req, timeout=120) as resp:
        data = json.loads(resp.read().decode("utf-8", errors="ignore"))
    raw = (((data.get("choices") or [{}])[0].get("message") or {}).get("content") or "").strip()
    start_idx = raw.find("{")
    if start_idx == -1:
        return {"pass": True, "issues": [], "patched_code": code, "patch_summary": "", "visual_report": visual_report}
    try:
        res, _ = json.JSONDecoder().raw_decode(raw, start_idx)
    except Exception:
        return {"pass": True, "issues": [], "patched_code": code, "patch_summary": "", "visual_report": visual_report}
    if not isinstance(res, dict):
        return {"pass": True, "issues": [], "patched_code": code, "patch_summary": "", "visual_report": visual_report}
    old_s, new_s = res.get("old", ""), res.get("new", "")
    patched = code
    if not res.get("pass") and old_s and old_s.strip():
        candidate = None
        _ol = [l.strip() for l in old_s.strip().splitlines()]
        _cl = code.splitlines()
        for _i in range(len(_cl) - len(_ol) + 1):
            if [_cl[_i + _k].strip() for _k in range(len(_ol))] == _ol:
                _ind = _cl[_i][:len(_cl[_i]) - len(_cl[_i].lstrip())]
                _rep = [(_ind + l.lstrip()) if l.strip() else l for l in new_s.splitlines()]
                candidate = "\n".join(_cl[:_i] + _rep + _cl[_i + len(_ol):])
                break
        if candidate is None and ("\n" in old_s) and (old_s in code):
            candidate = code.replace(old_s, new_s, 1)
        if candidate is not None:
            try:
                compile(candidate, "<persistent-patch>", "exec")
                patched = candidate
            except SyntaxError:
                patched = code
    return {
        "pass": bool(res.get("pass", True)),
        "issues": res.get("issues", []),
        "patched_code": patched,
        "patch_summary": res.get("patch_summary", ""),
        "visual_report": visual_report,
    }
