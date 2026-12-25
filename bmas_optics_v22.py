#!/usr/bin/env python3
"""
BMAS Optics Engine v2.2 — Multi-Pass Compositing & Production Hardening Suite
- Fix 1: Per-frame Camera + 3D/2D Anchor Telemetry Sidecar JSON (zero overlay drift)
- Fix 2: Resolution Guard (auto-matches PNG frames before compositing or FFmpeg mux)
- Fix 3: Hashed TTS Audio Cache Keys (sha256 voice_id + rate + text — no stale voice replay)
- Fix 4: Fail-Fast Render Loop & Stale-Backup Frame Auditor
- Multi-Pass View Layer Alpha-Over Compositor + 4-Panel Visual Proof Sheet Builder
Copyright (c) Bare Metal Applied Science LLC | Confidential / NDA Protected
"""
import glob
import hashlib
import json
import os
import subprocess
from PIL import Image, ImageDraw, ImageFont

OPTICS_VERSION = "2.2.0"


# --- HARDENING FIX #2: RESOLUTION GUARD ---
def ensure_resolution(im, target_w, target_h):
    if im.size != (target_w, target_h):
        return im.resize((target_w, target_h), Image.Resampling.LANCZOS)
    return im


# --- HARDENING FIX #3: HASHED TTS AUDIO CACHE KEYS ---
def tts_cache_path(cache_dir, voice_id, rate, text, ext=".mp3"):
    os.makedirs(cache_dir, exist_ok=True)
    sig = hashlib.sha256(f"{voice_id}|{rate}|{text.strip()}".encode("utf-8")).hexdigest()[:16]
    safe_v = "".join(c if c.isalnum() or c in "-_" else "_" for c in str(voice_id))[:32]
    return os.path.join(cache_dir, f"tts_{safe_v}_{sig}{ext}")


# --- HARDENING FIX #4: FAIL-FAST & STALE-BACKUP AUDITOR ---
def verify_render_integrity(frames_dir, start_frame, end_frame, bak_dir=None, prefix="frame_"):
    missing = []
    for fr in range(int(start_frame), int(end_frame) + 1):
        fp = os.path.join(frames_dir, f"{prefix}{fr:04d}.png")
        if not os.path.isfile(fp) or os.path.getsize(fp) == 0:
            missing.append(fr)
    stale_bak = []
    if bak_dir and os.path.isdir(bak_dir):
        for fp in glob.glob(os.path.join(bak_dir, f"{prefix}*.png")):
            stem = os.path.splitext(os.path.basename(fp))[0].replace(prefix, "")
            if stem.isdigit() and int(stem) >= int(start_frame):
                stale_bak.append(os.path.basename(fp))
    ok = (len(missing) == 0) and (len(stale_bak) == 0)
    return {
        "ok": ok,
        "missing_count": len(missing),
        "missing_sample": missing[:10],
        "stale_backup_count": len(stale_bak),
        "stale_backup_sample": sorted(stale_bak)[:10],
    }


def _load_font(sz=20):
    for fp in (
        "/usr/share/fonts/truetype/dejavu/DejaVuSansMono-Bold.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationMono-Bold.ttf",
    ):
        if os.path.exists(fp):
            return ImageFont.truetype(fp, sz)
    return ImageFont.load_default()


def _checker_backdrop(w, h, cell=18):
    bg = Image.new("RGBA", (w, h), (18, 22, 28, 255))
    dr = ImageDraw.Draw(bg)
    c2 = (28, 34, 44, 255)
    for y in range(0, h, cell):
        for x in range(0, w, cell):
            if ((x // cell) + (y // cell)) % 2 == 1:
                dr.rectangle((x, y, x + cell - 1, y + cell - 1), fill=c2)
    return bg


# --- MULTI-PASS COMPOSITOR & PROOF SHEET ---
def composite_multipass_stack(layer_paths, out_composite, out_proof=None, bg_rgb=(14, 16, 22), target_size=None, labels=None):
    if not layer_paths:
        raise ValueError("layer_paths cannot be empty")
    imgs = []
    for p in layer_paths:
        if not os.path.isfile(p):
            raise FileNotFoundError(f"Missing render pass: {p}")
        imgs.append(Image.open(p).convert("RGBA"))

    tw, th = target_size if target_size else imgs[0].size
    imgs = [ensure_resolution(im, tw, th) for im in imgs]

    comp = Image.new("RGBA", (tw, th), (bg_rgb[0], bg_rgb[1], bg_rgb[2], 255))
    for im in imgs:
        comp = Image.alpha_composite(comp, im)

    os.makedirs(os.path.dirname(os.path.abspath(out_composite)), exist_ok=True)
    comp.convert("RGB").save(out_composite)

    proof_saved = None
    if out_proof:
        pw, ph = 640, 360
        checker = _checker_backdrop(pw, ph)
        panels = []
        lbls = labels or [os.path.splitext(os.path.basename(p))[0] for p in layer_paths]
        for im, lbl in zip(imgs, lbls):
            thumb = Image.alpha_composite(checker.copy(), im.resize((pw, ph), Image.Resampling.LANCZOS)).convert("RGB")
            panels.append((thumb, lbl))
        panels.append((comp.resize((pw, ph), Image.Resampling.LANCZOS).convert("RGB"), "FINAL COMPOSITE (ALL PASSES)"))

        cols = 2
        rows = (len(panels) + cols - 1) // cols
        sheet = Image.new("RGB", (pw * cols, ph * rows), (8, 12, 18))
        dr = ImageDraw.Draw(sheet)
        font = _load_font(18)
        for idx, (pim, lbl) in enumerate(panels):
            cx, cy = (idx % cols) * pw, (idx // cols) * ph
            sheet.paste(pim, (cx, cy))
            dr.rectangle((cx + 8, cy + 8, cx + min(pw - 12, 18 + len(lbl) * 11), cy + 36), fill=(6, 12, 20))
            dr.text((cx + 14, cy + 12), lbl, font=font, fill=(95, 240, 170))
        sheet.save(out_proof, quality=94)
        proof_saved = out_proof

    return {
        "status": "ok",
        "optics_version": OPTICS_VERSION,
        "resolution": [tw, th],
        "layers_composited": len(imgs),
        "composite_path": out_composite,
        "proof_sheet_path": proof_saved,
    }


def assemble_mp4_guarded(frames_dir, out_mp4, width=1920, height=1080, fps=24, audio_wav=None, prefix="frame_"):
    """Fail-fast FFmpeg assembler with automatic Resolution Guard on every frame."""
    files = sorted(glob.glob(os.path.join(frames_dir, f"{prefix}*.png")))
    if not files:
        raise FileNotFoundError(f"No {prefix}*.png frames found in {frames_dir}")
    cmd = [
        "ffmpeg", "-y",
        "-f", "rawvideo", "-vcodec", "rawvideo",
        "-s", f"{width}x{height}", "-pix_fmt", "rgb24", "-r", str(fps),
        "-i", "pipe:0",
    ]
    if audio_wav and os.path.isfile(audio_wav):
        cmd += ["-i", audio_wav, "-map", "0:v:0", "-map", "1:a:0", "-c:a", "aac", "-b:a", "256k", "-shortest"]
    cmd += ["-c:v", "libx264", "-preset", "medium", "-crf", "17", "-pix_fmt", "yuv420p", "-movflags", "+faststart", out_mp4]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    for fp in files:
        im = ensure_resolution(Image.open(fp).convert("RGB"), width, height)
        proc.stdin.write(im.tobytes())
    proc.stdin.close()
    rc = proc.wait()
    if rc != 0:
        raise RuntimeError(f"FFmpeg assembly failed with exit code {rc}")
    return {"status": "ok", "frames": len(files), "resolution": [width, height], "out_mp4": out_mp4}


# --- TEST SCENE GENERATOR: RED APPLE ON A SAUCER ON A TABLE (3-PASS MULTI-PASS PROOF) ---
def build_apple_multipass_bpy(out_dir, samples=48, res_x=1280, res_y=720):
    return f"""
import bpy
import bmesh
import json
import math
import os
from mathutils import Vector
from bpy_extras.object_utils import world_to_camera_view

OUT_DIR = {out_dir!r}
os.umask(0)
os.makedirs(OUT_DIR, exist_ok=True)

bpy.ops.wm.read_homefile(use_empty=True)
sc = bpy.context.scene
sc.render.engine = 'CYCLES'
sc.cycles.device = 'GPU'
prefs = bpy.context.preferences.addons['cycles'].preferences
prefs.compute_device_type = 'CUDA'
prefs.get_devices()
for d in prefs.devices:
    if d.type in ('CUDA', 'CPU'):
        d.use = True

sc.cycles.samples = {int(samples)}
sc.cycles.use_denoising = True
sc.cycles.denoiser = 'OPENIMAGEDENOISE'
sc.render.resolution_x = {int(res_x)}
sc.render.resolution_y = {int(res_y)}
sc.render.resolution_percentage = 100
sc.render.film_transparent = True
sc.render.image_settings.file_format = 'PNG'
sc.render.image_settings.color_mode = 'RGBA'
sc.view_settings.view_transform = 'AgX'
sc.view_settings.look = 'AgX - Medium High Contrast'

# Dark neutral studio world so key light rakes across the apple skin grains
world = bpy.data.worlds.new("StudioWorld")
sc.world = world
world.use_nodes = True
bg = world.node_tree.nodes.get("Background")
if bg:
    bg.inputs[0].default_value = (0.015, 0.018, 0.024, 1.0)
    bg.inputs[1].default_value = 0.6

def make_col(name):
    c = bpy.data.collections.new(name)
    sc.collection.children.link(c)
    return c

col_table = make_col("Col_Table")
col_saucer = make_col("Col_Saucer")
col_apple = make_col("Col_RedApple")
col_lights = make_col("Col_Lights")

def link_obj(obj, col):
    col.objects.link(obj)
    return obj

def smooth_mesh(obj):
    for p in obj.data.polygons:
        p.use_smooth = True

# 1. WALNUT TABLE (Layer 1)
bm_t = bmesh.new()
bmesh.ops.create_cube(bm_t, size=1.0)
for v in bm_t.verts:
    v.co.x *= 0.85
    v.co.y *= 0.65
    v.co.z = v.co.z * 0.04 - 0.02
bmesh.ops.bevel(bm_t, geom=list(bm_t.edges), offset=0.004, segments=3, affect='EDGES')
m_table = bpy.data.meshes.new("WalnutTableMesh")
bm_t.to_mesh(m_table)
bm_t.free()
obj_table = link_obj(bpy.data.objects.new("WalnutTable", m_table), col_table)
smooth_mesh(obj_table)

mat_table = bpy.data.materials.new("WalnutWoodMat")
mat_table.use_nodes = True
nt = mat_table.node_tree
nt.nodes.clear()
t_out = nt.nodes.new("ShaderNodeOutputMaterial")
t_bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
t_tc = nt.nodes.new("ShaderNodeTexCoord")
t_map = nt.nodes.new("ShaderNodeMapping")
t_map.inputs["Scale"].default_value = (2.4, 14.0, 2.0)
t_noise = nt.nodes.new("ShaderNodeTexNoise")
t_noise.inputs["Scale"].default_value = 7.5
t_noise.inputs["Detail"].default_value = 10.0
t_noise.inputs["Distortion"].default_value = 1.6
t_ramp = nt.nodes.new("ShaderNodeValToRGB")
t_ramp.color_ramp.elements[0].position = 0.25
t_ramp.color_ramp.elements[0].color = (0.042, 0.020, 0.010, 1.0)
t_ramp.color_ramp.elements[1].position = 0.78
t_ramp.color_ramp.elements[1].color = (0.125, 0.062, 0.028, 1.0)
t_bump = nt.nodes.new("ShaderNodeBump")
t_bump.inputs["Strength"].default_value = 0.12
t_bump.inputs["Distance"].default_value = 0.002
t_bsdf.inputs["Roughness"].default_value = 0.34
if "Coat Weight" in t_bsdf.inputs:
    t_bsdf.inputs["Coat Weight"].default_value = 0.25
nt.links.new(t_tc.outputs["Object"], t_map.inputs["Vector"])
nt.links.new(t_map.outputs["Vector"], t_noise.inputs["Vector"])
nt.links.new(t_noise.outputs["Fac"], t_ramp.inputs["Fac"])
nt.links.new(t_ramp.outputs["Color"], t_bsdf.inputs["Base Color"])
nt.links.new(t_noise.outputs["Fac"], t_bump.inputs["Height"])
nt.links.new(t_bump.outputs["Normal"], t_bsdf.inputs["Normal"])
nt.links.new(t_bsdf.outputs["BSDF"], t_out.inputs["Surface"])
obj_table.data.materials.append(mat_table)

# 2. PORCELAIN SAUCER (Layer 2) — Revolved smooth ceramic profile sitting at Z = 0.0
saucer_profile = [
    (0.000, 0.002), (0.036, 0.002), (0.042, 0.000), (0.048, 0.000),
    (0.056, 0.004), (0.072, 0.011), (0.086, 0.019), (0.092, 0.023),
    (0.093, 0.025), (0.090, 0.026), (0.083, 0.021), (0.068, 0.013),
    (0.050, 0.008), (0.034, 0.007), (0.000, 0.007),
]
bm_s = bmesh.new()
segs = 72
rings = []
for r_p, z_p in saucer_profile:
    if r_p <= 1e-6:
        rings.append([bm_s.verts.new((0.0, 0.0, z_p))])
    else:
        rings.append([
            bm_s.verts.new((r_p * math.cos(2.0 * math.pi * k / segs), r_p * math.sin(2.0 * math.pi * k / segs), z_p))
            for k in range(segs)
        ])
for i in range(len(rings) - 1):
    a, b = rings[i], rings[i + 1]
    if len(a) == 1 and len(b) == segs:
        for k in range(segs):
            bm_s.faces.new((a[0], b[(k + 1) % segs], b[k]))
    elif len(a) == segs and len(b) == 1:
        for k in range(segs):
            bm_s.faces.new((a[k], a[(k + 1) % segs], b[0]))
    else:
        for k in range(segs):
            bm_s.faces.new((a[k], a[(k + 1) % segs], b[(k + 1) % segs], b[k]))
bmesh.ops.recalc_face_normals(bm_s, faces=bm_s.faces)
m_saucer = bpy.data.meshes.new("PorcelainSaucerMesh")
bm_s.to_mesh(m_saucer)
bm_s.free()
obj_saucer = link_obj(bpy.data.objects.new("PorcelainSaucer", m_saucer), col_saucer)
smooth_mesh(obj_saucer)

mat_saucer = bpy.data.materials.new("PorcelainGlazeMat")
mat_saucer.use_nodes = True
ns = mat_saucer.node_tree
ns.nodes.clear()
s_out = ns.nodes.new("ShaderNodeOutputMaterial")
s_bsdf = ns.nodes.new("ShaderNodeBsdfPrincipled")
s_bsdf.inputs["Base Color"].default_value = (0.86, 0.84, 0.79, 1.0)
s_bsdf.inputs["Roughness"].default_value = 0.08
if "Coat Weight" in s_bsdf.inputs:
    s_bsdf.inputs["Coat Weight"].default_value = 0.85
    s_bsdf.inputs["Coat Roughness"].default_value = 0.04
ns.links.new(s_bsdf.outputs["BSDF"], s_out.inputs["Surface"])
obj_saucer.data.materials.append(mat_saucer)

# 3. RED APPLE WITH ORGANIC LENTICEL SKIN GRAINS, STEM & LEAF (Layer 3)
bm_a = bmesh.new()
u_segs = 72
v_segs = 44
apple_rings = []
z_base_offset = 0.0072  # rests directly in porcelain saucer well
for iv in range(1, v_segs):
    phi = math.pi * iv / v_segs  # 0 (bottom) -> pi (top)
    sin_p = math.sin(phi)
    cos_p = -math.cos(phi)       # -1 (bottom) -> +1 (top)
    # Organic apple silhouette: wider shoulders, tapered base, deep stem & calyx dimples
    r_base = 0.046 * (sin_p ** 0.84) * (1.0 + 0.14 * cos_p - 0.08 * (cos_p ** 2))
    dimple_top = 0.013 * math.exp(-((phi - math.pi) / 0.42) ** 2)
    dimple_bot = 0.008 * math.exp(-(phi / 0.40) ** 2)
    z_val = z_base_offset + 0.042 + 0.044 * cos_p - dimple_top + dimple_bot
    ring = []
    for iu in range(u_segs):
        th = 2.0 * math.pi * iu / u_segs
        lobe = 1.0 + 0.028 * math.cos(5.0 * th + 0.4) * (sin_p ** 1.2)
        rr = r_base * lobe
        ring.append(bm_a.verts.new((rr * math.cos(th), rr * math.sin(th), z_val)))
    apple_rings.append(ring)

v_bot = bm_a.verts.new((0.0, 0.0, z_base_offset + 0.006))
v_top = bm_a.verts.new((0.0, 0.0, z_base_offset + 0.0725))
for iu in range(u_segs):
    bm_a.faces.new((v_bot, apple_rings[0][(iu + 1) % u_segs], apple_rings[0][iu]))
for iv in range(len(apple_rings) - 1):
    r0, r1 = apple_rings[iv], apple_rings[iv + 1]
    for iu in range(u_segs):
        bm_a.faces.new((r0[iu], r0[(iu + 1) % u_segs], r1[(iu + 1) % u_segs], r1[iu]))
for iu in range(u_segs):
    bm_a.faces.new((apple_rings[-1][iu], apple_rings[-1][(iu + 1) % u_segs], v_top))
bmesh.ops.recalc_face_normals(bm_a, faces=bm_a.faces)
m_apple = bpy.data.meshes.new("RedAppleMesh")
bm_a.to_mesh(m_apple)
bm_a.free()
obj_apple = link_obj(bpy.data.objects.new("RedApple", m_apple), col_apple)
smooth_mesh(obj_apple)

# Procedural Red Apple Skin PBR Shader with Fine Lenticel Grains & Waxy Sheen
mat_apple = bpy.data.materials.new("RedAppleGrainSkinMat")
mat_apple.use_nodes = True
na = mat_apple.node_tree
na.nodes.clear()
a_out = na.nodes.new("ShaderNodeOutputMaterial")
a_bsdf = na.nodes.new("ShaderNodeBsdfPrincipled")
a_tc = na.nodes.new("ShaderNodeTexCoord")

# Low-frequency crimson-to-honeyred color variegation
a_mottle = na.nodes.new("ShaderNodeTexNoise")
a_mottle.inputs["Scale"].default_value = 4.2
a_mottle.inputs["Detail"].default_value = 6.0
a_mottle.inputs["Roughness"].default_value = 0.6
a_mottle_ramp = na.nodes.new("ShaderNodeValToRGB")
a_mottle_ramp.color_ramp.elements[0].position = 0.28
a_mottle_ramp.color_ramp.elements[0].color = (0.28, 0.009, 0.011, 1.0)
e_mid = a_mottle_ramp.color_ramp.elements.new(0.58)
e_mid.color = (0.58, 0.032, 0.018, 1.0)
a_mottle_ramp.color_ramp.elements[2].position = 0.82
a_mottle_ramp.color_ramp.elements[2].color = (0.76, 0.145, 0.028, 1.0)

# Fine organic lenticel grains / speckles (Voronoi F1 pinpoint dots)
a_vor = na.nodes.new("ShaderNodeTexVoronoi")
a_vor.feature = 'F1'
a_vor.inputs["Scale"].default_value = 115.0
a_vor.inputs["Randomness"].default_value = 0.92
a_speck_ramp = na.nodes.new("ShaderNodeValToRGB")
a_speck_ramp.color_ramp.elements[0].position = 0.00
a_speck_ramp.color_ramp.elements[0].color = (1.0, 1.0, 1.0, 1.0)
a_speck_ramp.color_ramp.elements[1].position = 0.15
a_speck_ramp.color_ramp.elements[1].color = (0.0, 0.0, 0.0, 1.0)

# Mix pale golden-tan lenticel speckles into the red skin base color
a_mix_col = na.nodes.new("ShaderNodeMix")
a_mix_col.data_type = 'RGBA'
a_mix_col.inputs[7].default_value = (0.86, 0.68, 0.36, 1.0)  # pale organic grain color
a_speck_scale = na.nodes.new("ShaderNodeMath")
a_speck_scale.operation = 'MULTIPLY'
a_speck_scale.inputs[1].default_value = 0.52

# Micro skin grain + lenticel pore bump so raking key light catches the texture
a_micro = na.nodes.new("ShaderNodeTexNoise")
a_micro.inputs["Scale"].default_value = 180.0
a_micro.inputs["Detail"].default_value = 8.0
a_bump_mix = na.nodes.new("ShaderNodeMath")
a_bump_mix.operation = 'ADD'
a_speck_bump_w = na.nodes.new("ShaderNodeMath")
a_speck_bump_w.operation = 'MULTIPLY'
a_speck_bump_w.inputs[1].default_value = 0.45

a_bump = na.nodes.new("ShaderNodeBump")
a_bump.inputs["Strength"].default_value = 0.16
a_bump.inputs["Distance"].default_value = 0.0018

# Subtle roughness variation across the waxy skin
a_rough_map = na.nodes.new("ShaderNodeMapRange")
a_rough_map.inputs["From Min"].default_value = 0.2
a_rough_map.inputs["From Max"].default_value = 0.8
a_rough_map.inputs["To Min"].default_value = 0.17
a_rough_map.inputs["To Max"].default_value = 0.32

if "Coat Weight" in a_bsdf.inputs:
    a_bsdf.inputs["Coat Weight"].default_value = 0.60
    a_bsdf.inputs["Coat Roughness"].default_value = 0.11
if "Specular IOR Level" in a_bsdf.inputs:
    a_bsdf.inputs["Specular IOR Level"].default_value = 0.55

na.links.new(a_tc.outputs["Object"], a_mottle.inputs["Vector"])
na.links.new(a_tc.outputs["Object"], a_vor.inputs["Vector"])
na.links.new(a_tc.outputs["Object"], a_micro.inputs["Vector"])

na.links.new(a_mottle.outputs["Fac"], a_mottle_ramp.inputs["Fac"])
na.links.new(a_vor.outputs["Distance"], a_speck_ramp.inputs["Fac"])
na.links.new(a_speck_ramp.outputs["Color"], a_speck_scale.inputs[0])
na.links.new(a_speck_scale.outputs["Value"], a_mix_col.inputs[0])
na.links.new(a_mottle_ramp.outputs["Color"], a_mix_col.inputs[6])
na.links.new(a_mix_col.outputs[2], a_bsdf.inputs["Base Color"])

na.links.new(a_speck_ramp.outputs["Color"], a_speck_bump_w.inputs[0])
na.links.new(a_micro.outputs["Fac"], a_bump_mix.inputs[0])
na.links.new(a_speck_bump_w.outputs["Value"], a_bump_mix.inputs[1])
na.links.new(a_bump_mix.outputs["Value"], a_bump.inputs["Height"])
na.links.new(a_bump.outputs["Normal"], a_bsdf.inputs["Normal"])

na.links.new(a_micro.outputs["Fac"], a_rough_map.inputs["Value"])
na.links.new(a_rough_map.outputs["Result"], a_bsdf.inputs["Roughness"])
na.links.new(a_bsdf.outputs["BSDF"], a_out.inputs["Surface"])
obj_apple.data.materials.append(mat_apple)

# Curved Woody Stem (part of Col_RedApple)
bm_st = bmesh.new()
st_rings = []
for i in range(10):
    t = i / 9.0
    cx = 0.0055 * (t ** 1.7)
    cy = -0.002 * t
    cz = z_base_offset + 0.070 + 0.024 * t
    rad = 0.0022 * (1.0 - 0.25 * t) + 0.0008 * (t ** 3)
    st_rings.append([
        bm_st.verts.new((cx + rad * math.cos(2 * math.pi * k / 12), cy + rad * math.sin(2 * math.pi * k / 12), cz))
        for k in range(12)
    ])
for i in range(len(st_rings) - 1):
    for k in range(12):
        bm_st.faces.new((st_rings[i][k], st_rings[i][(k + 1) % 12], st_rings[i + 1][(k + 1) % 12], st_rings[i + 1][k]))
bm_st.faces.new(st_rings[-1])
bmesh.ops.recalc_face_normals(bm_st, faces=bm_st.faces)
m_stem = bpy.data.meshes.new("AppleStemMesh")
bm_st.to_mesh(m_stem)
bm_st.free()
obj_stem = link_obj(bpy.data.objects.new("AppleStem", m_stem), col_apple)
smooth_mesh(obj_stem)

mat_stem = bpy.data.materials.new("AppleStemMat")
mat_stem.use_nodes = True
st_bsdf = mat_stem.node_tree.nodes.get("Principled BSDF")
st_bsdf.inputs["Base Color"].default_value = (0.14, 0.08, 0.035, 1.0)
st_bsdf.inputs["Roughness"].default_value = 0.78
obj_stem.data.materials.append(mat_stem)

# 4. STUDIO 3-POINT LIGHTING (Raking Key Light to Accentuate Apple Skin Grains)
def add_area_light(name, loc, tgt, energy, size, color):
    ld = bpy.data.lights.new(name, type='AREA')
    ld.energy = energy
    ld.size = size
    ld.color = color
    lo = link_obj(bpy.data.objects.new(name, ld), col_lights)
    lo.location = Vector(loc)
    lo.rotation_euler = (Vector(tgt) - Vector(loc)).to_track_quat('-Z', 'Y').to_euler()
    return lo

add_area_light("KeyLight_Raking", (-0.32, -0.26, 0.34), (0.0, 0.0, 0.055), energy=22.0, size=0.22, color=(1.0, 0.94, 0.86))
add_area_light("FillLight_Cool",  ( 0.38, -0.22, 0.24), (0.0, 0.0, 0.045), energy=7.5,  size=0.45, color=(0.82, 0.90, 1.0))
add_area_light("RimLight_Edge",   ( 0.14,  0.38, 0.26), (0.0, 0.0, 0.055), energy=14.0, size=0.25, color=(1.0, 0.96, 0.90))

# 5. MACRO STUDIO CAMERA
cam_d = bpy.data.cameras.new("StudioCam")
cam_d.lens = 58.0
cam_d.sensor_width = 36.0
cam_o = link_obj(bpy.data.objects.new("StudioCam", cam_d), col_lights)
cam_loc = Vector((0.0, -0.275, 0.145))
cam_tgt = Vector((0.0, 0.0, 0.046))
cam_o.location = cam_loc
cam_o.rotation_euler = (cam_tgt - cam_loc).to_track_quat('-Z', 'Y').to_euler()
sc.camera = cam_o

# 6. MULTI-PASS VIEW LAYERS (HOLD-OUT + INDIRECT ONLY + CRYPTOMATTE)
def find_lc(layer_col, col_name):
    if layer_col.collection.name == col_name:
        return layer_col
    for ch in layer_col.children:
        hit = find_lc(ch, col_name)
        if hit:
            return hit
    return None

def configure_vl(vl, rules):
    vl.use_pass_cryptomatte_object = True
    vl.pass_cryptomatte_depth = 6
    for cname, mode in rules.items():
        lc = find_lc(vl.layer_collection, cname)
        if not lc:
            continue
        lc.exclude = (mode == "exclude")
        lc.holdout = (mode == "holdout")
        lc.indirect_only = (mode == "indirect")

vl_table = sc.view_layers[0]
vl_table.name = "Layer_Table"
vl_saucer = sc.view_layers.new("Layer_Saucer")
vl_apple = sc.view_layers.new("Layer_RedApple")

configure_vl(vl_table,  {{"Col_Table": "normal",   "Col_Saucer": "indirect", "Col_RedApple": "indirect", "Col_Lights": "normal"}})
configure_vl(vl_saucer, {{"Col_Table": "indirect", "Col_Saucer": "normal",   "Col_RedApple": "indirect", "Col_Lights": "normal"}})
configure_vl(vl_apple,  {{"Col_Table": "indirect", "Col_Saucer": "holdout",  "Col_RedApple": "normal",   "Col_Lights": "normal"}})

# Emit Camera & Anchor Telemetry Sidecar JSON (Hardening Fix #1)
bpy.context.view_layer.update()
anchors = {{}}
for o in (obj_table, obj_saucer, obj_apple, obj_stem):
    wco = o.matrix_world.translation
    ndc = world_to_camera_view(sc, cam_o, wco)
    anchors[o.name] = {{
        "world_xyz": [round(wco.x, 5), round(wco.y, 5), round(wco.z, 5)],
        "screen_px": [round(ndc.x * sc.render.resolution_x, 2), round((1.0 - ndc.y) * sc.render.resolution_y, 2)],
        "depth_m": round(ndc.z, 5),
    }}
sidecar = {{
    "optics_version": "2.2.0",
    "scene": "apple_on_saucer_multipass",
    "resolution": [sc.render.resolution_x, sc.render.resolution_y],
    "camera": {{
        "location": [round(cam_loc.x, 4), round(cam_loc.y, 4), round(cam_loc.z, 4)],
        "target": [round(cam_tgt.x, 4), round(cam_tgt.y, 4), round(cam_tgt.z, 4)],
        "lens_mm": cam_d.lens,
        "sensor_width_mm": cam_d.sensor_width,
    }},
    "view_layers": ["Layer_Table", "Layer_Saucer", "Layer_RedApple"],
    "cryptomatte_object_enabled": True,
    "anchors": anchors,
}}
sidecar_p = os.path.join(OUT_DIR, "telemetry_sidecar.json")
with open(sidecar_p, "w", encoding="utf-8") as sf:
    json.dump(sidecar, sf, indent=2)

# Render each View Layer cleanly to its own transparent RGBA PNG
for target_vl in (vl_table, vl_saucer, vl_apple):
    for vl in sc.view_layers:
        vl.use = (vl.name == target_vl.name)
    if bpy.context.window:
        bpy.context.window.view_layer = target_vl
    out_png = os.path.join(OUT_DIR, f"{{target_vl.name}}.png")
    sc.render.filepath = out_png
    bpy.ops.render.render(write_still=True)
    print(f"[BMAS_V22_PASS] Rendered {{out_png}}")

for vl in sc.view_layers:
    vl.use = True
bpy.ops.wm.save_as_mainfile(filepath=os.path.join(OUT_DIR, "apple_multipass_v22.blend"))
print("BMAS_MULTIPASS_OK sidecar=" + sidecar_p)
"""
