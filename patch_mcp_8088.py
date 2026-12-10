import os, re, shutil, subprocess, tempfile, time, py_compile

TARGET = "/home/jeff/blender_mcp_http_8088.py"
BACKUP = f"{TARGET}.bak.{time.strftime('%Y%m%d_%H%M%S')}"
shutil.copy2(TARGET, BACKUP)
print(f"[backup] {BACKUP}")

try:
    with open(TARGET, "r", encoding="utf-8") as f:
        src = f.read()

    # 1. Inject BMAS Toolbar (Copy BPY, Copy Console, Work Dir, Online Search Toggle) + Horizontal Split Bar
    old_grid = '''    <div class="bottom-grid">
      <div class="subcol">
        <textarea id="bpy" placeholder="Generated or pasted Blender 5.1 bpy script appears here..."></textarea>
      </div>
      <div class="subcol">'''

    new_grid = '''    <div id="bmasToolbar" style="display:flex;flex-wrap:wrap;gap:8px;align-items:center;padding:6px 10px;background:#0d1117;border-bottom:1px solid #30363d;font-size:12px;">
      <button type="button" onclick="bmasCopyPane('bpy', this)" title="Copy BPY code to clipboard">📋 Copy BPY</button>
      <button type="button" onclick="bmasCopyPane('viewOut', this)" title="Copy Console/Trace to clipboard">📋 Copy Console</button>
      <span style="color:#8b949e;margin-left:6px;">Work Dir (Local/NFS/URI):</span>
      <input id="bmasWorkDir" type="text" value="/home/jeff/blender_renders" style="flex:1 1 220px;min-width:160px;background:#161b22;color:#c9d1d9;border:1px solid #30363d;border-radius:4px;padding:3px 7px;font-family:monospace;font-size:12px;">
      <button type="button" onclick="bmasSetWorkDir()" title="Validate and apply working directory">Set Dir</button>
      <button type="button" id="bmasOnlineBtn" onclick="bmasToggleOnline()" style="border-color:#6e7681;color:#8b949e;" title="Gate outbound web/doc search on Prometheus Proxy (:8085)">🌐 Online Search: OFF</button>
    </div>
    <div class="bottom-grid" id="bmasBottomGrid">
      <div class="subcol" id="bmasLeftCol">
        <textarea id="bpy" placeholder="Generated or pasted Blender 5.1 bpy script appears here..."></textarea>
      </div>
      <div id="bmasVSplit" title="Drag left or right to resize BPY and Console panes"></div>
      <div class="subcol" id="bmasRightCol">'''

    if 'id="bmasToolbar"' not in src:
        assert old_grid in src, "Anchor 'bottom-grid' not found in HTML"
        src = src.replace(old_grid, new_grid, 1)

    # 2. Inject CSS + JS for Horizontal Split, Copy, WorkDir, and Online Search Gate
    old_shim = '<div class="dev-shim">'
    patch_assets = '''<style id="bmas-patch-css">
  #bmasBottomGrid { display: flex !important; flex-direction: row !important; gap: 0 !important; }
  #bmasLeftCol { flex: 1 1 50%; min-width: 180px; display: flex; flex-direction: column; }
  #bmasRightCol { flex: 1 1 50%; min-width: 180px; display: flex; flex-direction: column; }
  #bmasVSplit { flex: 0 0 8px; cursor: col-resize; background: #21262d; border-left: 1px solid #30363d; border-right: 1px solid #30363d; user-select: none; }
  #bmasVSplit:hover, #bmasVSplit.dragging { background: #00d4ff; }
</style>
<script id="bmas-patch-js">
(function() {
  const grid = document.getElementById('bmasBottomGrid');
  const leftCol = document.getElementById('bmasLeftCol');
  const rightCol = document.getElementById('bmasRightCol');
  const vSplit = document.getElementById('bmasVSplit');
  if (grid && leftCol && rightCol && vSplit) {
    let dragging = false;
    vSplit.addEventListener('mousedown', (e) => {
      dragging = true;
      vSplit.classList.add('dragging');
      e.preventDefault();
    });
    window.addEventListener('mousemove', (e) => {
      if (!dragging) return;
      const rect = grid.getBoundingClientRect();
      const pct = Math.max(15, Math.min(85, ((e.clientX - rect.left) / rect.width) * 100));
      leftCol.style.flex = '0 0 ' + pct.toFixed(2) + '%';
      rightCol.style.flex = '1 1 ' + (100 - pct).toFixed(2) + '%';
    });
    window.addEventListener('mouseup', () => {
      if (!dragging) return;
      dragging = false;
      vSplit.classList.remove('dragging');
    });
  }

  window.bmasCopyPane = async function(id, btn) {
    const el = document.getElementById(id);
    if (!el) return;
    const text = (el.value !== undefined) ? el.value : (el.textContent || '');
    try {
      await navigator.clipboard.writeText(text);
    } catch (_) {
      const ta = document.createElement('textarea');
      ta.value = text;
      document.body.appendChild(ta);
      ta.select();
      document.execCommand('copy');
      document.body.removeChild(ta);
    }
    if (btn) {
      const orig = btn.textContent;
      btn.textContent = '✅ Copied';
      setTimeout(() => { btn.textContent = orig; }, 1200);
    }
  };

  window.bmasSetWorkDir = async function() {
    const inp = document.getElementById('bmasWorkDir');
    const out = document.getElementById('viewOut');
    if (!inp) return;
    try {
      const res = await fetch('/api/workdir', {
        method: 'POST',
        headers: {'Content-Type': 'application/json'},
        body: JSON.stringify({ path: inp.value.trim() })
      });
      const data = await res.json();
      if (out) out.textContent = data.ok ? '[WORKDIR OK] ' + data.render_dir : '[WORKDIR ERROR] ' + (data.error || 'Failed');
    } catch (e) {
      if (out) out.textContent = '[WORKDIR ERROR] ' + e.message;
    }
  };

  let onlineEnabled = false;
  function renderOnlineBtn() {
    const btn = document.getElementById('bmasOnlineBtn');
    if (!btn) return;
    btn.textContent = onlineEnabled ? '🌐 Online Search: ON' : '🌐 Online Search: OFF';
    btn.style.borderColor = onlineEnabled ? '#3fb950' : '#6e7681';
    btn.style.color = onlineEnabled ? '#3fb950' : '#8b949e';
  }
  window.bmasToggleOnline = async function() {
    const proxyUrl = 'http://' + window.location.hostname + ':8085/api/proxy/online_search';
    try {
      const res = await fetch(proxyUrl, {
        method: 'POST',
        headers: {'Content-Type': 'application/json'},
        body: JSON.stringify({ enabled: !onlineEnabled })
      });
      const data = await res.json();
      onlineEnabled = Boolean(data.enabled);
      renderOnlineBtn();
    } catch (e) {
      const out = document.getElementById('viewOut');
      if (out) out.textContent = '[ONLINE GATE ERROR] Proxy :8085 unreachable: ' + e.message;
    }
  };

  fetch('/api/workdir').then(r => r.json()).then(d => {
    const inp = document.getElementById('bmasWorkDir');
    if (inp && d.render_dir) inp.value = d.render_dir;
  }).catch(() => {});
})();
</script>
'''

    if 'id="bmas-patch-js"' not in src:
        assert old_shim in src, "Anchor 'dev-shim' not found in HTML"
        src = src.replace(old_shim, patch_assets + old_shim, 1)

    # 3. Add GET /api/version and GET /api/workdir
    old_get = '        if path == "/gpu_inventory":'
    new_get = '''        if path == "/api/version":
            self.send_json(200, {"blender_version": "5.1", "mcp_port": 8088, "render_dir": RENDER_DIR, "status": "ok"})
            return

        if path == "/api/workdir":
            self.send_json(200, {"ok": True, "render_dir": RENDER_DIR})
            return

        if path == "/gpu_inventory":'''

    if 'if path == "/api/version":' not in src:
        assert old_get in src, "Anchor '/gpu_inventory' not found in do_GET"
        src = src.replace(old_get, new_get, 1)

    # 4. Add POST /api/workdir + Pre-Flight BPY Audit Guard in POST /run_bpy
    old_post = '        if path == "/run_bpy":'
    new_post = '''        if path == "/api/workdir":
            global RENDER_DIR
            body = self.read_json()
            new_path = str(body.get("path", "")).strip()
            if not new_path:
                self.send_json(400, {"ok": False, "error": "Working directory cannot be empty"})
                return
            if "://" in new_path:
                RENDER_DIR = new_path
                self.send_json(200, {"ok": True, "render_dir": RENDER_DIR})
                return
            try:
                os.makedirs(new_path, exist_ok=True)
                probe = os.path.join(new_path, ".bmas_write_test")
                with open(probe, "w", encoding="utf-8") as tf:
                    tf.write("ok")
                os.remove(probe)
                RENDER_DIR = new_path
                self.send_json(200, {"ok": True, "render_dir": RENDER_DIR})
            except Exception as e:
                self.send_json(400, {"ok": False, "error": f"Path not writable: {e}"})
            return

        if path == "/run_bpy":'''

    if 'if path == "/api/workdir":' not in src:
        assert old_post in src, "Anchor '/run_bpy' not found in do_POST"
        src = src.replace(old_post, new_post, 1)

    old_empty_chk = '''            if not code.strip():
                self.send_json(400, {"error": "Empty bpy code"})
                return'''
    new_empty_chk = '''            if not code.strip():
                self.send_json(400, {"error": "Empty bpy code"})
                return
            if re.search(r"operation\\s*=\\s*['\\\"]SQUARE_ROOT['\\\"]", code):
                self.send_json(400, {"error": "[BMAS BPY AUDIT] Blocked invalid Blender 5.1 enum 'SQUARE_ROOT' (use 'POWER' with 0.5)."})
                return
            if re.search(r"\\.links\\.new\\s*\\([^\\n]*\\(\\s*[0-9.]+\\s*,\\s*[0-9.]+\\s*,\\s*[0-9.]+", code):
                self.send_json(400, {"error": "[BMAS BPY AUDIT] Blocked raw tuple passed into NodeLinks.new() (assign .default_value instead)."})
                return'''

    if "[BMAS BPY AUDIT]" not in src:
        assert old_empty_chk in src, "Anchor 'Empty bpy code' not found in do_POST"
        src = src.replace(old_empty_chk, new_empty_chk, 1)

    with open(TARGET, "w", encoding="utf-8") as f:
        f.write(src)

    # 5. Syntax Pre-Checks (Python + Embedded JS)
    py_compile.compile(TARGET, doraise=True)
    m_js = re.search(r'<script id="bmas-patch-js">([\s\S]*?)</script>', src)
    assert m_js, "Injected JS block missing"
    with tempfile.NamedTemporaryFile("w", suffix=".js", delete=False, encoding="utf-8") as jf:
        jf.write(m_js.group(1))
        tmp_js = jf.name
    try:
        p = subprocess.run(["node", "--check", tmp_js], text=True, capture_output=True, timeout=10)
        if p.returncode != 0:
            raise RuntimeError(f"JS syntax check failed:\n{p.stderr.strip()}")
    finally:
        os.unlink(tmp_js)

    print("[PASS] Patched, Python-compiled, and JS-verified /home/jeff/blender_mcp_http_8088.py")

except Exception as e:
    shutil.copy2(BACKUP, TARGET)
    print(f"[FAIL] {e}")
    print(f"[RESTORED] Rolled back {TARGET} from {BACKUP}")
    raise SystemExit(1)
