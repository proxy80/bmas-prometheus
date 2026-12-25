import json
import os
import re
import urllib.request

ASSET_DIR = os.path.abspath(os.environ.get("BMAS_ASSET_DIR") or os.path.join(os.environ.get("PROMETHEUS_HOME") or os.environ.get("BMAS_HOME") or os.path.dirname(os.path.abspath(__file__)), "assets_3d"))
CACHE_DIR = os.path.join(ASSET_DIR, "cache")
os.makedirs(CACHE_DIR, exist_ok=True)

HEADERS = {"User-Agent": "BMAS-Blender-MCP/1.0"}
_PH_INDEX_CACHE = None

def _http_get_json(url, timeout=15):
    req = urllib.request.Request(url, headers=HEADERS)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8", errors="ignore"))

def scan_local_assets():
    found = []
    for root, _, files in os.walk(ASSET_DIR):
        for f in files:
            if f.lower().endswith((".glb", ".gltf", ".blend", ".obj", ".fbx")):
                found.append(os.path.join(root, f))
    return sorted(found)

def _extract_keywords(prompt):
    stop = {"a","an","the","in","on","at","to","of","for","with","and","or","by","from","into","near","under","over","is","are","be","photorealistic","cinematic","blender","scene","render","shot","camera","lighting","daylight","high","detail","red","blue","black","white","dark","wet"}
    words = re.findall(r"[a-zA-Z0-9]{3,}", prompt.lower())
    return [w for w in words if w not in stop][:12]

def fetch_polyhaven_models(prompt, max_results=2):
    global _PH_INDEX_CACHE
    downloaded = []
    try:
        if _PH_INDEX_CACHE is None:
            _PH_INDEX_CACHE = _http_get_json("https://api.polyhaven.com/assets?t=models", timeout=20)
        kws = set(_extract_keywords(prompt))
        if not kws:
            return []

        scored = []
        for aid, meta in _PH_INDEX_CACHE.items():
            hay = " ".join([aid, meta.get("name", ""), " ".join(meta.get("tags", [])), " ".join(meta.get("categories", []))]).lower()
            score = sum(1 for k in kws if k in hay)
            if score > 0:
                scored.append((score, aid, meta.get("name", aid)))
        scored.sort(reverse=True)

        for _, aid, name in scored[:max_results]:
            out_path = os.path.join(CACHE_DIR, f"{aid}.gltf")
            if os.path.exists(out_path):
                downloaded.append((name, out_path))
                continue
            files_data = _http_get_json(f"https://api.polyhaven.com/files/{aid}", timeout=15)
            gltf_info = files_data.get("gltf", {})
            # Pick lowest-res (1k or 2k) for fast download & RTX 3070 VRAM safety
            res_key = next((k for k in ("1k", "2k", "4k") if k in gltf_info), None)
            if not res_key:
                continue
            entry = gltf_info[res_key].get("gltf", {})
            url = entry.get("url")
            if not url:
                continue
            # Download main .gltf and any included bin/textures
            asset_sub = os.path.join(CACHE_DIR, aid)
            os.makedirs(asset_sub, exist_ok=True)
            main_file = os.path.join(asset_sub, f"{aid}.gltf")
            urllib.request.urlretrieve(url, main_file)
            for inc_rel, inc_meta in (entry.get("include") or {}).items():
                inc_url = inc_meta.get("url")
                if inc_url:
                    inc_dest = os.path.join(asset_sub, inc_rel)
                    os.makedirs(os.path.dirname(inc_dest), exist_ok=True)
                    if not os.path.exists(inc_dest):
                        urllib.request.urlretrieve(inc_url, inc_dest)
            downloaded.append((name, main_file))
    except Exception as e:
        print(f"[ASSETS] Poly Haven fetch warning: {e}")
    return downloaded

def resolve_assets_for_prompt(prompt, internet_mode=False):
    assets = []
    # 1. Always check local library first
    kws = _extract_keywords(prompt)
    for path in scan_local_assets():
        base = os.path.basename(path).lower()
        if any(k in base for k in kws):
            assets.append((os.path.basename(path), path))

    # 2. If Internet Mode is ON, fetch matching CC0 models from Poly Haven
    if internet_mode:
        assets.extend(fetch_polyhaven_models(prompt, max_results=2))

    if not assets:
        return ""

    lines = [
        "\n[BMAS ASSET MANIFEST — REAL 3D MODELS AVAILABLE ON DISK]",
        "DO NOT build these hero objects from primitive cubes/spheres. Import them directly:",
    ]
    for name, path in assets[:4]:
        if path.lower().endswith((".glb", ".gltf")):
            lines.append(f"- {name}: `bpy.ops.import_scene.gltf(filepath=r'{path}')`")
        elif path.lower().endswith(".blend"):
            lines.append(f"- {name}: append collections/objects from `r'{path}'`")
        elif path.lower().endswith(".obj"):
            lines.append(f"- {name}: `bpy.ops.wm.obj_import(filepath=r'{path}')`")
    lines.append("After importing, center/scale the imported objects appropriately and ground them at Z=0.\n")
    return "\n".join(lines)
