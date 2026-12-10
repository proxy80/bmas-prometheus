import shutil, time, py_compile

TARGET = "prometheus_proxy.py"
BACKUP = f"{TARGET}.bak.audit_translator.{time.strftime('%Y%m%d_%H%M%S')}"
shutil.copy2(TARGET, BACKUP)
print(f"[backup] {BACKUP}")

with open(TARGET, "r", encoding="utf-8") as f:
    src = f.read()

# 1. Add Blender MCP Audit Translator + Online Search helpers right after verify_code_blocks()
HELPER_CODE = '''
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
        f"[BMAS AUDIT TRANSLATOR | TARGET: {ver}]\\n"
        "MANDATORY BPY SYNTAX RULES:\\n"
        "1. NEVER use 'SQUARE_ROOT' or 'SQRT' on ShaderNodeMath; use 'POWER' with exponent 0.5.\\n"
        "2. NEVER pass raw Python color/vector tuples into NodeLinks.new(); assign .default_value or link a NodeSocket.\\n"
        "3. Use clean Cycles node wiring (ShaderNodeTexNoise, ShaderNodeValToRGB, ShaderNodeMapRange, "
        "ShaderNodeMixShader, ShaderNodeBsdfPrincipled, ShaderNodeBsdfTransparent, ShaderNodeBump).\\n"
        "4. Respect the user's configured OUT_DIR / working directory without hardcoding invalid paths."
    )

def audit_bpy_idioms(code):
    errs = []
    if re.search(r"operation\\s*=\\s*['\\\"]SQUARE_ROOT['\\\"]", code):
        errs.append("Invalid Blender 5.1+ ShaderNodeMath enum 'SQUARE_ROOT' (use 'POWER' with 0.5).")
    if re.search(r"\\.links\\.new\\s*\\([^\\n]*\\(\\s*[0-9.]+\\s*,\\s*[0-9.]+\\s*,\\s*[0-9.]+", code):
        errs.append("Raw color/vector tuple passed into NodeLinks.new() (assign .default_value instead).")
    return errs
'''

if "BMAS BLENDER MCP AUDIT TRANSLATOR" not in src:
    anchor = "def post_upstream("
    assert anchor in src, "Anchor 'def post_upstream(' not found"
    src = src.replace(anchor, HELPER_CODE + "\n\n" + anchor, 1)

# 2. Hook audit_bpy_idioms() into verify_code_blocks() for Python blocks
old_py_block = '''        elif lang in ("py", "python"):
            try:
                ast.parse(code)
            except SyntaxError as e:
                errors.append(f"Block #{idx} Python SyntaxError line {e.lineno}: {e.msg}")'''

new_py_block = '''        elif lang in ("py", "python"):
            try:
                ast.parse(code)
            except SyntaxError as e:
                errors.append(f"Block #{idx} Python SyntaxError line {e.lineno}: {e.msg}")
            if "import bpy" in code or "bpy." in code:
                for b_err in audit_bpy_idioms(code):
                    errors.append(f"Block #{idx} BPY Audit: {b_err}")'''

if "audit_bpy_idioms(code)" not in src:
    assert old_py_block in src, "Python block anchor in verify_code_blocks not found"
    src = src.replace(old_py_block, new_py_block, 1)

# 3. Inject BPY idiom header into /v1/chat/completions when prompt mentions bpy/blender
old_chat_hook = '        if self.path.startswith("/v1/chat/completions"):'
new_chat_hook = '''        if self.path == "/api/proxy/online_search":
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
                log_audit("info", "Injected BMAS Blender MCP Audit Translator header into 35B request")'''

if "/api/proxy/online_search" not in src:
    assert old_chat_hook in src, "Chat completions anchor not found"
    src = src.replace(old_chat_hook, new_chat_hook, 1)

with open(TARGET, "w", encoding="utf-8") as f:
    f.write(src)

py_compile.compile(TARGET, doraise=True)
print("[ok] Patched and verified prometheus_proxy.py")
