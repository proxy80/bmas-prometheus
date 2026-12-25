import os as _mp_os
_BMAS_PREVIEW_HOME = _mp_os.path.abspath(_mp_os.environ.get("PROMETHEUS_HOME") or _mp_os.environ.get("BMAS_HOME") or _mp_os.path.dirname(_mp_os.path.abspath(__file__)))
_BMAS_PREVIEW_RENDER_DIR = _mp_os.path.abspath(_mp_os.environ.get("BMAS_RENDER_DIR") or _mp_os.path.join(_BMAS_PREVIEW_HOME, "renders"))

# ==============================================================================
# BARE METAL APPLIED SCIENCE LLC (BMAS) - CONFIDENTIAL & PROPRIETARY
# Module  : BMAS Floating Media, Audio Mux & Live MP4 Previewer Blueprint v1.2
# Copyright (c) 2026 Bare Metal Applied Science LLC. All Rights Reserved.
# ==============================================================================

import os
import subprocess
import tempfile
from flask import Blueprint, Response, jsonify, request, send_file

preview_bp = Blueprint("bmas_media_preview", __name__)


@preview_bp.after_request
def _add_cors(resp):
    resp.headers["Access-Control-Allow-Origin"] = "*"
    resp.headers["Access-Control-Allow-Headers"] = "Content-Type"
    resp.headers["Access-Control-Allow-Methods"] = "GET, POST, OPTIONS"
    return resp


RENDERS_ROOT = os.environ.get("BMAS_RENDERS_ROOT", os.path.expanduser("~/blender_renders"))
EXPORTS_ROOT = os.path.join(RENDERS_ROOT, "exports")
ACTIVE_HINT_FILE = "/tmp/bmas_active_render_dir"
MEDIA_EXTS = (".png", ".jpg", ".jpeg", ".gif", ".mp4", ".stl")
AUDIO_EXTS = (".wav", ".mp3", ".m4a", ".aac", ".ogg")


def _newest_media_mtime(folder):
    best = 0.0
    try:
        with os.scandir(folder) as it:
            for entry in it:
                if entry.is_file() and entry.name.lower().endswith(MEDIA_EXTS):
                    mt = entry.stat().st_mtime
                    if mt > best:
                        best = mt
    except OSError:
        pass
    return best


def _discover_dirs():
    candidates = []
    if os.path.isdir(RENDERS_ROOT):
        for name in os.listdir(RENDERS_ROOT):
            full = os.path.join(RENDERS_ROOT, name)
            if os.path.isdir(full):
                mt = _newest_media_mtime(full)
                if mt > 0:
                    candidates.append((mt, full))
    candidates.sort(key=lambda x: x[0], reverse=True)
    dirs = [d for _, d in candidates]

    active = None
    if os.path.isfile(ACTIVE_HINT_FILE):
        try:
            hint = open(ACTIVE_HINT_FILE).read().strip()
            if os.path.isdir(hint):
                active = hint
        except OSError:
            pass
    if not active:
        active = dirs[0] if dirs else RENDERS_ROOT
    if active not in dirs and os.path.isdir(active):
        dirs.insert(0, active)
    return active, dirs


@preview_bp.route("/api/preview/dirs", methods=["GET"])
def api_preview_dirs():
    active, dirs = _discover_dirs()
    return jsonify({"active_dir": active, "dirs": dirs})


@preview_bp.route("/api/preview/list", methods=["GET"])
def api_preview_list():
    d = (request.args.get("dir") or "").strip()
    if not d or not os.path.isdir(d):
        return jsonify({"error": f"Directory not found: {d}", "files": [], "items": [], "stls": [], "audios": [], "frame_count": 0}), 404

    files = []
    items = []
    audios = []
    frame_count = 0
    for name in sorted(os.listdir(d)):
        low = name.lower()
        if low.endswith(".tmp.mp4"):
            continue
        full_p = os.path.join(d, name)
        if not os.path.isfile(full_p):
            continue
        if low.endswith(MEDIA_EXTS):
            files.append(name)
            try:
                st = os.stat(full_p)
                sz, mt = st.st_size, st.st_mtime
            except OSError:
                sz, mt = 0, 0.0
            ext = os.path.splitext(low)[1].lstrip(".")
            items.append({"name": name, "size": sz, "mtime": mt, "ext": ext})
            if low.endswith((".png", ".jpg", ".jpeg")):
                frame_count += 1
        elif low.endswith(AUDIO_EXTS):
            audios.append(name)

    mp4s = [f for f in files if f.lower().endswith(".mp4")]
    stls = [f for f in files if f.lower().endswith(".stl")]
    latest_img = next((f for f in reversed(files) if f.lower().endswith((".png", ".jpg", ".jpeg", ".gif"))), None)
    return jsonify({
        "dir": d,
        "frame_count": frame_count,
        "mp4s": mp4s,
        "stls": stls,
        "audios": audios,
        "latest_img": latest_img,
        "files": files[-200:],
        "items": items,
    })


@preview_bp.route("/api/preview/file", methods=["GET"])
def api_preview_file():
    d = os.path.realpath((request.args.get("dir") or "").strip())
    name = os.path.basename((request.args.get("name") or "").strip())
    download = (request.args.get("download") or "").strip() in ("1", "true", "yes")
    path = os.path.realpath(os.path.join(d, name))
    if not path.startswith(d + os.sep) or not os.path.isfile(path):
        return jsonify({"error": "File not found"}), 404
    return send_file(path, conditional=True, as_attachment=download, download_name=name)


@preview_bp.route("/api/preview/build_mp4", methods=["POST", "OPTIONS"])
def api_preview_build_mp4():
    if request.method == "OPTIONS":
        return ("", 204)
    data = request.get_json(silent=True) or {}
    d = (data.get("dir") or "").strip()
    fps = int(data.get("fps") or 24)
    audio_name = os.path.basename((data.get("audio") or "").strip())
    out_path = (data.get("out_path") or "").strip()

    if not d or not os.path.isdir(d):
        return jsonify({"error": f"Directory not found: {d}"}), 404

    imgs = sorted(
        f for f in os.listdir(d)
        if f.lower().endswith((".png", ".jpg", ".jpeg"))
    )
    if not imgs:
        return jsonify({"error": "No PNG/JPG frames found in working directory."}), 400

    audio_full = None
    if audio_name:
        cand = os.path.realpath(os.path.join(d, audio_name))
        if cand.startswith(os.path.realpath(d) + os.sep) and os.path.isfile(cand):
            audio_full = cand

    if out_path:
        final_mp4 = os.path.abspath(os.path.expanduser(out_path))
        if not final_mp4.lower().endswith(".mp4"):
            final_mp4 += ".mp4"
        os.makedirs(os.path.dirname(final_mp4), exist_ok=True)
        tmp_mp4 = final_mp4 + ".tmp.mp4"
        out_name = os.path.basename(final_mp4)
    elif os.access(d, os.W_OK):
        out_name = "live_preview.mp4"
        tmp_mp4 = os.path.join(d, "live_preview.tmp.mp4")
        final_mp4 = os.path.join(d, out_name)
    else:
        os.makedirs(EXPORTS_ROOT, exist_ok=True)
        folder_tag = os.path.basename(d.rstrip(os.sep)) or "render"
        out_name = f"{folder_tag}_live_preview.mp4"
        final_mp4 = os.path.join(EXPORTS_ROOT, out_name)
        tmp_mp4 = os.path.join(EXPORTS_ROOT, f"{folder_tag}_live_preview.tmp.mp4")

    with tempfile.NamedTemporaryFile("w", suffix=".txt", delete=False) as lf:
        list_path = lf.name
        dur = 1.0 / max(1, fps)
        for img in imgs:
            full = os.path.join(d, img).replace("'", "'\\''")
            lf.write(f"file '{full}'\nduration {dur:.6f}\n")
        last_full = os.path.join(d, imgs[-1]).replace("'", "'\\''")
        lf.write(f"file '{last_full}'\n")

    try:
        cmd = ["ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", list_path]
        if audio_full:
            cmd += ["-i", audio_full, "-map", "0:v:0", "-map", "1:a:0"]
        cmd += [
            "-vf", f"setpts=N/({max(1, fps)}*TB),scale=trunc(iw/2)*2:trunc(ih/2)*2", "-r", str(max(1, fps)),
            "-c:v", "libx264", "-preset", "ultrafast", "-crf", "22",
            "-pix_fmt", "yuv420p", "-movflags", "+faststart",
        ]
        if audio_full:
            cmd += ["-c:a", "aac", "-b:a", "192k", "-shortest"]
        cmd.append(tmp_mp4)

        res = subprocess.run(cmd, capture_output=True, text=True, timeout=1200)
        if res.returncode != 0:
            return jsonify({"error": res.stderr[-400:]}), 500
        os.replace(tmp_mp4, final_mp4)
    finally:
        if os.path.exists(list_path):
            os.remove(list_path)
        if os.path.exists(tmp_mp4):
            os.remove(tmp_mp4)

    return jsonify({
        "ok": True,
        "file": out_name,
        "saved_dir": os.path.dirname(final_mp4),
        "saved_path": final_mp4,
        "frames": len(imgs),
        "audio": audio_name if audio_full else None,
    })


WIDGET_JS = r"""
(function() {
  if (document.getElementById('bmas-media-modal')) return;

  const API_BASE = window.location.protocol + "//" + window.location.hostname + ":5000";
  const style = document.createElement('style');
  style.textContent = `
    #bmas-media-modal {
      display: none; position: fixed; top: 80px; left: 80px; width: 760px; height: 520px;
      min-width: 460px; min-height: 320px; resize: both; overflow: hidden; z-index: 9999;
      background: #0b1120; border: 1px solid #38bdf8; border-radius: 10px;
      box-shadow: 0 18px 48px rgba(0,0,0,0.75); flex-direction: column;
      font-family: ui-monospace, SFMono-Regular, Menlo, monospace; color: #e2e8f0;
    }
    #bmas-mm-hdr {
      display: flex; align-items: center; justify-content: space-between; gap: 8px;
      padding: 8px 12px; background: #0f172a; border-bottom: 1px solid #1e293b;
      cursor: move; user-select: none;
    }
    .bmas-dots { display: flex; gap: 6px; align-items: center; }
    .bmas-dot { width: 10px; height: 10px; border-radius: 50%; display: inline-block; }
    #bmas-mm-bar {
      display: flex; flex-wrap: wrap; gap: 6px; padding: 8px 10px;
      background: #111827; border-bottom: 1px solid #1e293b; align-items: center;
      position: relative;
    }
    #bmas-mm-bar select, #bmas-mm-bar input {
      background: #020617; color: #e2e8f0; border: 1px solid #334155;
      border-radius: 5px; padding: 4px 7px; font: 12px monospace;
    }
    #bmas-mm-bar button, #bmas-mm-hdr button, #bmas-mm-file-pop button {
      background: #1e293b; color: #38bdf8; border: 1px solid #334155;
      border-radius: 5px; padding: 4px 9px; font: 600 11px monospace; cursor: pointer;
    }
    #bmas-mm-bar button:hover, #bmas-mm-hdr button:hover, #bmas-mm-file-pop button:hover {
      background: #38bdf8; color: #020617;
    }
    #bmas-mm-file-btn {
      max-width: 240px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap;
      background: #020617 !important; color: #e2e8f0 !important;
      border: 1px solid #38bdf866 !important; text-align: left;
    }
    #bmas-mm-file-pop {
      display: none; position: absolute; top: 100%; left: 10px; right: 10px;
      z-index: 999999; background: #0b1120; border: 1px solid #38bdf8;
      border-radius: 8px; box-shadow: 0 14px 36px rgba(0,0,0,0.85);
      flex-direction: column; max-height: 360px; margin-top: 4px; overflow: hidden;
    }
    #bmas-mm-pop-ctrl {
      display: flex; flex-wrap: wrap; gap: 5px; padding: 8px;
      background: #111827; border-bottom: 1px solid #1e293b; align-items: center;
    }
    #bmas-mm-pop-ctrl input {
      flex: 1 1 160px; min-width: 120px; background: #020617; color: #e2e8f0;
      border: 1px solid #334155; border-radius: 4px; padding: 4px 8px; font: 12px monospace;
    }
    .bmas-pop-act { background: #38bdf8 !important; color: #020617 !important; }
    #bmas-mm-pop-list {
      overflow-y: auto; max-height: 295px; padding: 4px 0;
    }
    .bmas-f-row {
      display: flex; align-items: center; gap: 8px; padding: 6px 10px;
      cursor: pointer; border-bottom: 1px solid #1e293b55; font: 12px monospace; color: #e2e8f0;
    }
    .bmas-f-row:hover { background: #1e293b; }
    .bmas-f-row.active { background: #0c4a6e; color: #fff; }
    .bmas-f-badge {
      font-size: 10px; font-weight: 700; padding: 2px 5px; border-radius: 4px;
      min-width: 34px; text-align: center; text-transform: uppercase; flex-shrink: 0;
    }
    .bmas-b-stl { background: #581c87; color: #e9d5ff; border: 1px solid #a855f7; }
    .bmas-b-mp4 { background: #14532d; color: #bbf7d0; border: 1px solid #22c55e; }
    .bmas-b-img { background: #78350f; color: #fde68a; border: 1px solid #f59e0b; }
    .bmas-f-name { flex: 1; word-break: break-all; line-height: 1.3; }
    .bmas-f-size { color: #94a3b8; font-size: 11px; white-space: nowrap; flex-shrink: 0; }
    #bmas-mm-stage {
      flex: 1; background: #020617; display: flex; align-items: center;
      justify-content: center; overflow: hidden; position: relative;
    }
    #bmas-mm-stage video, #bmas-mm-stage img {
      max-width: 100%; max-height: 100%; object-fit: contain;
    }
    .bmas-stl-card {
      background: #0f172a; border: 1px solid #a855f788; border-radius: 10px;
      padding: 20px 24px; max-width: 520px; width: 90%; text-align: center;
      font-family: monospace; color: #e2e8f0; box-shadow: 0 8px 28px rgba(0,0,0,0.6);
    }
    #bmas-mm-status {
      padding: 5px 10px; font-size: 11px; color: #94a3b8;
      background: #0f172a; border-top: 1px solid #1e293b;
      display: flex; justify-content: space-between;
    }
  `;
  document.head.appendChild(style);

  const modal = document.createElement('div');
  modal.id = 'bmas-media-modal';
  modal.innerHTML = `
    <div id="bmas-mm-hdr">
      <div class="bmas-dots">
        <span class="bmas-dot" style="background:#ef4444"></span>
        <span class="bmas-dot" style="background:#f59e0b"></span>
        <span class="bmas-dot" style="background:#22c55e"></span>
        <strong style="margin-left:6px;font-size:12px;color:#38bdf8;">BMAS LIVE MEDIA, STL & MP4 PREVIEW</strong>
      </div>
      <div style="display:flex;gap:6px;">
        <button id="bmas-mm-dl" title="Download current file">⬇ Download</button>
        <button id="bmas-mm-fs" title="Fullscreen">⛶ Fullscreen</button>
        <button id="bmas-mm-close" title="Close">✕</button>
      </div>
    </div>
    <div id="bmas-mm-bar">
      <select id="bmas-mm-dir-sel" style="max-width:170px;"></select>
      <input id="bmas-mm-dir-in" type="text" placeholder="Working dir..." style="flex:1;min-width:120px;" />
      <button id="bmas-mm-refresh">↻ Scan</button>
      <button id="bmas-mm-file-btn" title="Open expandable sortable file browser">📂 Files ▾</button>
      <select id="bmas-mm-audio-sel" title="Audio track to mux into MP4" style="max-width:155px;">
        <option value="">🔇 No Audio</option>
      </select>
      <button id="bmas-mm-build" style="border-color:#22c55e;color:#4ade80;">▶ Build Live MP4</button>
      <button id="bmas-mm-export" style="border-color:#f59e0b;color:#fbbf24;">💾 Export MP4</button>
      <div id="bmas-mm-file-pop">
        <div id="bmas-mm-pop-ctrl">
          <input id="bmas-mm-search" type="text" placeholder="Filter filename (e.g. porsche, stl, mp4)..." />
          <button data-flt="all" class="bmas-flt bmas-pop-act">All</button>
          <button data-flt="stl" class="bmas-flt">STL</button>
          <button data-flt="mp4" class="bmas-flt">MP4</button>
          <button data-flt="img" class="bmas-flt">IMG</button>
          <button id="bmas-sort-size" title="Toggle sort by file size">Size ↓</button>
          <button id="bmas-sort-name" title="Toggle alphabetical sort">Name A-Z</button>
          <button id="bmas-sort-time" class="bmas-pop-act" title="Toggle sort by newest">Newest ↓</button>
          <button id="bmas-pop-close" title="Close file picker">✕</button>
        </div>
        <div id="bmas-mm-pop-list"></div>
      </div>
    </div>
    <div id="bmas-mm-stage"><span style="color:#64748b;font-size:12px;">Select a directory or click Build Live MP4</span></div>
    <div id="bmas-mm-status">
      <span id="bmas-mm-msg">Ready</span>
      <span id="bmas-mm-count">0 frames</span>
    </div>
  `;
  document.body.appendChild(modal);

  const dirSel = modal.querySelector('#bmas-mm-dir-sel');
  const dirIn = modal.querySelector('#bmas-mm-dir-in');
  const fileBtn = modal.querySelector('#bmas-mm-file-btn');
  const filePop = modal.querySelector('#bmas-mm-file-pop');
  const popList = modal.querySelector('#bmas-mm-pop-list');
  const searchIn = modal.querySelector('#bmas-mm-search');
  const audioSel = modal.querySelector('#bmas-mm-audio-sel');
  const stage = modal.querySelector('#bmas-mm-stage');
  const msgEl = modal.querySelector('#bmas-mm-msg');
  const cntEl = modal.querySelector('#bmas-mm-count');

  let allItems = [];
  let currentFile = "";
  let sortKey = "mtime";
  let sortDir = -1;
  let typeFilter = "all";

  function fmtSize(b) {
    if (!b || b < 0) return "0 B";
    if (b < 1024) return b + " B";
    if (b < 1048576) return (b / 1024).toFixed(1) + " KB";
    if (b < 1073741824) return (b / 1048576).toFixed(2) + " MB";
    return (b / 1073741824).toFixed(2) + " GB";
  }

  function attachStlToPrompt(fullPath) {
    const nl = String.fromCharCode(10);
    const snippet = `[ATTACHED STL: ${fullPath}] Import using Blender 5.1 bpy.ops.wm.stl_import(filepath="${fullPath}"), normalize mm-to-meters scale if oversized, center origin to geometry, apply smooth shading + WeightedNormal, and stage/recolor/animate per my prompt: `;
    const cands = [
      document.querySelector('#prompt'),
      document.querySelector('#promptInput'),
      document.querySelector('#userPrompt'),
      document.querySelector('#bmasPrompt'),
      ...Array.from(document.querySelectorAll('textarea')).filter(t => !modal.contains(t) && t.offsetParent !== null)
    ].filter(Boolean);
    if (cands.length) {
      const ta = cands[0];
      ta.value = ta.value.trim() ? (snippet + nl + ta.value) : snippet;
      ta.dispatchEvent(new Event('input', { bubbles: true }));
      ta.focus();
      msgEl.textContent = `Attached STL to prompt: ${fullPath}`;
    } else {
      navigator.clipboard && navigator.clipboard.writeText(snippet);
      msgEl.textContent = `Copied STL import directive to clipboard: ${fullPath}`;
    }
  }

  function showMedia(dir, name) {
    if (!dir || !name) return;
    currentFile = name;
    const item = allItems.find(x => x.name === name);
    const szTxt = item ? ` (${fmtSize(item.size)})` : "";
    fileBtn.textContent = `📂 ${name}${szTxt} ▾`;
    const low = name.toLowerCase();
    const url = `${API_BASE}/api/preview/file?dir=${encodeURIComponent(dir)}&name=${encodeURIComponent(name)}&t=${Date.now()}`;
    if (low.endsWith('.mp4')) {
      stage.innerHTML = `<video src="${url}" controls autoplay loop playsinline></video>`;
    } else if (low.endsWith('.stl')) {
      const fullPath = dir.replace(/\/+$/, '') + '/' + name;
      stage.innerHTML = `
        <div class="bmas-stl-card">
          <div style="font-size:28px;margin-bottom:6px;">🧊</div>
          <div style="color:#e9d5ff;font-size:14px;font-weight:700;word-break:break-all;">${name}</div>
          <div style="color:#94a3b8;font-size:11px;margin:6px 0 14px;word-break:break-all;">${fullPath} • ${fmtSize(item ? item.size : 0)}</div>
          <div style="display:flex;gap:8px;justify-content:center;flex-wrap:wrap;">
            <button id="bmas-stl-attach" style="background:#7e22ce;color:#fff;border:1px solid #c084fc;padding:7px 14px;border-radius:6px;cursor:pointer;font:700 12px monospace;">⚡ Attach STL to Prompt</button>
            <button id="bmas-stl-copy" style="background:#1e293b;color:#38bdf8;border:1px solid #334155;padding:7px 12px;border-radius:6px;cursor:pointer;font:600 12px monospace;">📋 Copy Path</button>
          </div>
          <div style="color:#64748b;font-size:11px;margin-top:12px;">Uses native Blender 5.1 bpy.ops.wm.stl_import() — ready for repainting, staging & animation.</div>
        </div>`;
      stage.querySelector('#bmas-stl-attach').onclick = () => attachStlToPrompt(fullPath);
      stage.querySelector('#bmas-stl-copy').onclick = () => {
        navigator.clipboard && navigator.clipboard.writeText(fullPath);
        msgEl.textContent = `Copied path: ${fullPath}`;
      };
    } else {
      stage.innerHTML = `<img src="${url}" alt="${name}" />`;
    }
    msgEl.textContent = `Viewing: ${name}${szTxt}`;
    renderFileList();
  }

  function renderFileList() {
    const q = (searchIn.value || "").trim().toLowerCase();
    let list = allItems.filter(it => {
      if (q && !it.name.toLowerCase().includes(q)) return false;
      if (typeFilter === "stl") return it.ext === "stl";
      if (typeFilter === "mp4") return it.ext === "mp4";
      if (typeFilter === "img") return it.ext !== "stl" && it.ext !== "mp4";
      return true;
    });
    list.sort((a, b) => {
      if (sortKey === "size") return (a.size - b.size) * sortDir;
      if (sortKey === "mtime") return (a.mtime - b.mtime) * sortDir;
      return a.name.localeCompare(b.name, undefined, { numeric: true }) * sortDir;
    });
    popList.innerHTML = "";
    if (!list.length) {
      popList.innerHTML = '<div style="padding:14px;color:#64748b;font:12px monospace;text-align:center;">No matching files</div>';
      return;
    }
    const dir = dirIn.value.trim();
    list.forEach(it => {
      const row = document.createElement('div');
      row.className = 'bmas-f-row' + (it.name === currentFile ? ' active' : '');
      const bCls = it.ext === 'stl' ? 'bmas-b-stl' : (it.ext === 'mp4' ? 'bmas-b-mp4' : 'bmas-b-img');
      row.innerHTML = `<span class="bmas-f-badge ${bCls}">${it.ext || 'file'}</span><span class="bmas-f-name">${it.name}</span><span class="bmas-f-size">${fmtSize(it.size)}</span>`;
      row.onclick = () => {
        filePop.style.display = 'none';
        showMedia(dir, it.name);
      };
      popList.appendChild(row);
    });
  }

  function updateSortButtons() {
    const bs = modal.querySelector('#bmas-sort-size');
    const bn = modal.querySelector('#bmas-sort-name');
    const bt = modal.querySelector('#bmas-sort-time');
    [bs, bn, bt].forEach(b => b.classList.remove('bmas-pop-act'));
    bs.textContent = sortKey === 'size' ? (sortDir < 0 ? 'Size ↓' : 'Size ↑') : 'Size';
    bn.textContent = sortKey === 'name' ? (sortDir > 0 ? 'Name A-Z' : 'Name Z-A') : 'Name';
    bt.textContent = sortKey === 'mtime' ? (sortDir < 0 ? 'Newest ↓' : 'Oldest ↑') : 'Newest';
    if (sortKey === 'size') bs.classList.add('bmas-pop-act');
    if (sortKey === 'name') bn.classList.add('bmas-pop-act');
    if (sortKey === 'mtime') bt.classList.add('bmas-pop-act');
  }

  modal.querySelector('#bmas-sort-size').onclick = () => {
    sortDir = (sortKey === 'size') ? -sortDir : -1; sortKey = 'size'; updateSortButtons(); renderFileList();
  };
  modal.querySelector('#bmas-sort-name').onclick = () => {
    sortDir = (sortKey === 'name') ? -sortDir : 1; sortKey = 'name'; updateSortButtons(); renderFileList();
  };
  modal.querySelector('#bmas-sort-time').onclick = () => {
    sortDir = (sortKey === 'mtime') ? -sortDir : -1; sortKey = 'mtime'; updateSortButtons(); renderFileList();
  };
  modal.querySelectorAll('.bmas-flt').forEach(btn => {
    btn.onclick = () => {
      typeFilter = btn.dataset.flt;
      modal.querySelectorAll('.bmas-flt').forEach(b => b.classList.remove('bmas-pop-act'));
      btn.classList.add('bmas-pop-act');
      renderFileList();
    };
  });
  searchIn.oninput = () => renderFileList();
  fileBtn.onclick = () => {
    filePop.style.display = filePop.style.display === 'flex' ? 'none' : 'flex';
    if (filePop.style.display === 'flex') { renderFileList(); searchIn.focus(); }
  };
  modal.querySelector('#bmas-pop-close').onclick = () => { filePop.style.display = 'none'; };

  async function scanDir(dir) {
    if (!dir) return;
    dirIn.value = dir;
    msgEl.textContent = 'Scanning...';
    const r = await fetch(`${API_BASE}/api/preview/list?dir=${encodeURIComponent(dir)}`);
    const j = await r.json();
    if (!r.ok) { msgEl.textContent = j.error || 'Scan failed'; return; }
    const stlCnt = (j.stls || []).length;
    cntEl.textContent = `${j.frame_count} frames | ${j.mp4s.length} mp4 | ${stlCnt} stl | ${(j.audios || []).length} audio`;

    const prevAudio = audioSel.value;
    audioSel.innerHTML = '<option value="">🔇 No Audio</option>';
    (j.audios || []).forEach(a => {
      const o = document.createElement('option');
      o.value = a; o.textContent = `🔊 ${a}`;
      audioSel.appendChild(o);
    });
    if (prevAudio && (j.audios || []).includes(prevAudio)) {
      audioSel.value = prevAudio;
    } else if ((j.audios || []).length) {
      audioSel.value = j.audios[0];
    }

    allItems = j.items || [];
    renderFileList();
    const preferred = (j.mp4s && j.mp4s[0]) || (j.stls && j.stls[0]) || j.latest_img || (allItems[0] && allItems[0].name);
    if (preferred) {
      showMedia(dir, preferred);
    } else {
      currentFile = "";
      fileBtn.textContent = "📂 Files (0) ▾";
      stage.innerHTML = '<span style="color:#64748b;font-size:12px;">No PNG/JPG/GIF/MP4/STL files in this directory.</span>';
      msgEl.textContent = 'Empty folder';
    }
  }

  async function loadDirs() {
    const r = await fetch(API_BASE + '/api/preview/dirs');
    const j = await r.json();
    dirSel.innerHTML = '';
    (j.dirs || []).forEach(d => {
      const o = document.createElement('option');
      o.value = d; o.textContent = d.split('/').pop() || d;
      dirSel.appendChild(o);
    });
    if (j.active_dir) {
      dirSel.value = j.active_dir;
      await scanDir(j.active_dir);
    }
  }

  window.bmasOpenMediaPreview = () => {
    modal.style.display = modal.style.display === 'flex' ? 'none' : 'flex';
    if (modal.style.display === 'flex' && !dirIn.value) loadDirs();
  };
  modal.querySelector('#bmas-mm-close').onclick = () => { modal.style.display = 'none'; filePop.style.display = 'none'; };
  modal.querySelector('#bmas-mm-fs').onclick = () => {
    const target = stage.querySelector('video, img') || modal;
    if (document.fullscreenElement) document.exitFullscreen();
    else if (target.requestFullscreen) target.requestFullscreen();
  };
  modal.querySelector('#bmas-mm-dl').onclick = () => {
    const dir = dirIn.value.trim();
    if (!dir || !currentFile) return;
    window.open(`${API_BASE}/api/preview/file?dir=${encodeURIComponent(dir)}&name=${encodeURIComponent(currentFile)}&download=1`, '_blank');
  };
  dirSel.onchange = () => scanDir(dirSel.value);
  modal.querySelector('#bmas-mm-refresh').onclick = () => scanDir(dirIn.value.trim());

  async function buildMp4(outPath) {
    const dir = dirIn.value.trim();
    if (!dir) return;
    const audio = audioSel.value;
    msgEl.textContent = outPath
      ? `Exporting MP4${audio ? ' + ' + audio : ''}...`
      : `Building CPU MP4 preview${audio ? ' + ' + audio : ''}...`;
    const r = await fetch(API_BASE + '/api/preview/build_mp4', {
      method: 'POST', headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({ dir, fps: 24, audio, out_path: outPath || "" })
    });
    const j = await r.json();
    if (!r.ok) { msgEl.textContent = `Error: ${j.error}`; return; }
    if (outPath) {
      msgEl.textContent = `Exported (${j.frames}f${j.audio ? ' + audio' : ''}) -> ${j.saved_path}`;
    } else {
      msgEl.textContent = `Built ${j.file} (${j.frames} frames${j.audio ? ' + ' + j.audio : ''})`;
      await scanDir(j.saved_dir || dir);
      showMedia(j.saved_dir || dir, j.file);
    }
  }

  modal.querySelector('#bmas-mm-build').onclick = () => buildMp4("");
  modal.querySelector('#bmas-mm-export').onclick = () => {
    const dir = dirIn.value.trim();
    if (!dir) return;
    const base = dir.split('/').filter(Boolean).pop() || 'render';
    const defPath = `renders/exports/${base}_export.mp4`;
    const chosen = prompt("Export MP4 destination path on workstation:", defPath);
    if (chosen && chosen.trim()) buildMp4(chosen.trim());
  };

  // Drag anywhere across the UI plane
  const hdr = modal.querySelector('#bmas-mm-hdr');
  let dragging = false, ox = 0, oy = 0;
  hdr.onmousedown = (e) => {
    if (e.target.tagName === 'BUTTON') return;
    dragging = true;
    ox = e.clientX - modal.offsetLeft;
    oy = e.clientY - modal.offsetTop;
  };
  window.addEventListener('mousemove', (e) => {
    if (!dragging) return;
    modal.style.left = Math.max(0, e.clientX - ox) + 'px';
    modal.style.top = Math.max(0, e.clientY - oy) + 'px';
  });
  window.addEventListener('mouseup', () => { dragging = false; });
})();
"""


@preview_bp.route("/api/preview/widget.js", methods=["GET"])
def api_preview_widget_js():
    return Response(WIDGET_JS, mimetype="application/javascript")
