# BMAS Project Prometheus — Master Repository & Architecture Index

**Release:** `v2.2.1` (Commit baseline: `1613268`, Tag: `v2.2.1`)  
**Repository:** `https://github.com/proxy80/bmas-prometheus`  
**Owner:** Bare Metal Applied Science LLC (BMAS) — Confidential & Proprietary  
**Architecture:** Environment-agnostic (`PROMETHEUS_HOME` / `BMAS_HOME`), zero hardcoded user paths, stripped Cython `.so` binaries (`-g0`).

---

## 1. Runtime Topology & Port Map

| Port | Service / Component | Primary Entrypoint / Binary | Role |
| :--- | :--- | :--- | :--- |
| **:5000** | Prometheus Control Plane | `prometheus_server.py` -> `prometheus_pkg/prometheus_core*.so` | Bare-metal `/dev/shm` MoE staging, 8-GPU telemetry, KV-cache governor, Oxmini Copilot, PKI/mTLS vault, `/api/preview/*` media proxy |
| **:8000** | Inference Front Door | `llama-server` / `llama-server-prism` / `coli` (behind proxy) | Active LLM inference endpoint (standard GGUF + PTQ1_0 ternary models) |
| **:8085** | Smart Proxy Control Plane | `prometheus_proxy.py` | Passive static syntax gate, audit translator, active inference GPU shield (`/api/proxy/status`) |
| **:8088** | Blender MCP HTTP Console (v2.2.1) | `blender_mcp_launcher.py` -> `prometheus_pkg/blender_mcp_bridge*.so` | Web UI, Auto-Heal, Persistent visual/scene-graph audit, multi-pass compositing API, VRAM eviction/reload |
| **:9876** | Headless Blender 5.1 Worker | LXC `blender-mcp` (`addon.py` TCP socket) | Isolated NVIDIA CUDA Cycles headless execution inside container |

---

## 2. Environment Variables & Portable Directory Layout

All shipped scripts and `.so` binaries resolve paths dynamically with zero hardcoded usernames:

| Variable | Default Resolution | Purpose |
| :--- | :--- | :--- |
| `PROMETHEUS_HOME` / `BMAS_HOME` | Script directory (or `/opt/bmas-prometheus`) | Application root & helper module import path |
| `BMAS_LOG_DIR` / `BMAS_MCP_LOG` | `${BMAS_HOME}/logs/blender_mcp_8088.log` | Designated MCP service log (served cleanly as `logs/blender_mcp_8088.log` via `/api/log_tail`) |
| `BMAS_RENDER_DIR` | `${BMAS_HOME}/renders` | Active working render directory (`Set Dir`), synced to host env, `bmas_persistent.RENDER_DIR`, and injected into every Blender script |
| `BMAS_ASSET_DIR` | `${BMAS_HOME}/assets_3d` | Local 3D asset library path |
| `BMAS_BRIDGE_PATH` | `${BMAS_HOME}/blender_mcp_launcher.py` | Diagnostic bridge target path |
| `BMAS_CONTROLLER_PORT` / `BMAS_ENGINE_PORT` | `5000` / `8000` | Overridable controller and inference ports |

---

## 3. Complete File-by-File Inventory

### Core Compiled Binaries & Build System
* **`prometheus_pkg/prometheus_core.cpython-312-x86_64-linux-gnu.so`** — Compiled Cython core orchestrator, hardware-bound license gate, `/dev/shm` zero-copy staging, and telemetry engine.
* **`prometheus_pkg/blender_mcp_bridge.cpython-312-x86_64-linux-gnu.so`** — Compiled Cython Blender MCP v2.2.1 HTTP server, UI, Auto-Heal, VRAM orchestrator, Multi-Pass API, and `Set Dir` permission/ownership enforcer (stripped, `0` user path leaks).
* **`bmas_media_preview.cpython-312-x86_64-linux-gnu.so`** & **`bmas_media_preview.py`** — Cython-compiled floating live media viewer, CPU `ffmpeg` rolling MP4 stitcher (`-preset ultrafast`), AAC audio muxer, and export tool.
* **`setup_prometheus_cython.py`** — Cython extension builder (`extra_compile_args=["-g0"]`) preventing GCC debug path leaks into `.so` binaries.
* **`requirements.txt`** — Python dependencies for isolated venv deployment.

### Prometheus Control Plane, Inference & GPU Orchestration
* **`prometheus_server.py`** — Main Flask control plane (`:5000`); resolves `prometheus_proxy.py` and `sys.executable` dynamically.
* **`prometheus_proxy.py`** — Smart Proxy (`:8085` / `:8000`) providing syntax gating and GPU shielding.
* **`gguf_preflight.py`** — Deterministic Preflight Ruleset 1.0 binary GGUF header validator (blocks incompatible runtime builds and pre-2026-09-10 DeepSeek V4.1 conversions).
* **`gpu_telemetry.py`** — Per-GPU session telemetry and live tok/s tracking.
* **`gpu_workers.py`** — Multi-GPU worker allocation and pool management.
* **`gpu_orchestrator_panel.html`** — Multi-GPU orchestration frontend panel.

### Blender 5.1 MCP, Optics Engine v2.2 & Diagnostics
* **`blender_mcp_launcher.py`** — Thin Python entrypoint launching the compiled `prometheus_pkg.blender_mcp_bridge` module.
* **`bmas_optics_v22.py`** — BMAS Optics Engine v2.2: multi-pass Cycles View Layer compositor (Holdout, Indirect Only, Cryptomatte), `build_apple_multipass_bpy()` deterministic proof builder, PIL RGBA stacker (`composite_multipass_stack`), Camera & Bounding-Box Anchor Telemetry Sidecar JSON, Resolution Guard, hashed TTS cache, and fail-fast render auditor.
* **`bmas_persistent.py`** — Persistent visual/scene-graph audit engine (`json.JSONDecoder().raw_decode()`, whole-line patching, `compile()` syntax gate, dynamically synced with `BMAS_RENDER_DIR`).
* **`bmas_assets.py`** — Dynamic 3D asset resolver (`BMAS_ASSET_DIR`).
* **`diag_blender_mcp.py`** — Built-in diagnostic suite auditing systemd services, GPU VRAM, LXC CUDA availability, `:9876` responsiveness, and 1-frame CUDA hybrid smoke tests.

### Deployment, Reset & Operations Scripts
* **`install_prometheus.sh`** — Bare-metal installer provisioning isolated `venv` (PEP 668 compliant, `--wheels-dir` offline support), `ffmpeg` preflight check, and dual-stack network config.
* **`launch_prometheus.sh`** — Detached control plane launcher supporting `BMAS_CONTROLLER_PORT` / `BMAS_ENGINE_PORT`.
* **`bmas_reset_prometheus.sh`** — Sterile `lsof`/`pgrep` process reaper, `/tmp/colibri.log` reset, and clean restart of `:5000` + `:8085` (logs to `${APP_DIR}/logs/prometheus_proxy.log`).
* **`mcp-reset.sh`** — Portable Blender MCP `:8088` reset script that clears `${BMAS_MCP_LOG}` before restarting `blender-mcp-8088.service` and querying `/api/version`.
* **`bmas_net_manager.sh`** — Idempotent dual-stack IPv6/IPv4, multi-home NIC, 802.1Q VLAN, and DHCP administration utility (`nmcli` / Netplan).
* **`package_engines.sh`** — CUDA inference engine packaging script.

### Documentation, Directories & Release Metadata
* **`README.md`** — Executive overview, 27B/8GB VRAM benchmarks (`55.08 tok/s`), DISA STIG FAQ, networking guide, and showcase catalog.
* **`PROMETHEUS_INDEX.md`** — This master repository index and progress log.
* **`docs/`** — Technical specifications including the BMAS Blender MCP v2.1 9-Rule STL Ingestion standard.
* **`assets/`** — Static SVG banners and visual showcase assets.
* **`dist/`** — Packaged release archives and checksums.
* **`.gitignore`** — Excludes `logs/`, `renders/`, `*.bak*`, and transient build artifacts.
* **`.nojekyll`** — Enables raw static GitHub Pages serving.

### Interactive WebGL Showcases & Benchmark References
* **`index.html`** & **`demo.html`** — GitHub Pages landing page and interactive Prometheus v1.2.2 sandbox (CPU candlestick ticker, `/dev/shm` gauge, 8-GPU switcher, 3D P1–P4 MLP Reactor).
* **`blackhole.html`** — 1-shot Three.js/GLSL Schwarzschild black hole (Gargantua) showcase.
* **`summer_palace.html`** — Yiheyuan Kunming Lake 3D astronomical ephemeris, GLSL water, and Web Audio showcase.
* **`bullet-train.html`**, **`bullettrain_v2.html`–`bullettrain_v8.html`**, **`aether-train-prometheus.html`** — Iterative Mach 2.0 Shinkansen WebGL simulations (`v7` benchmark, `v8` FPV drone showrunner).
* **`starship_mars.html`** & **`expanse-battle.html`** — Aerospace and orbital combat WebGL demos.
* **`three.min.js`** — Bundled Three.js runtime for offline/Pages rendering.
* **`castle_35b.png`**, **`castle_ff.png`**, **`castle_test.png`**, **`fins-wrong.png`** — Visual benchmark and regression reference renders.

### Historical / Dev Patch Utilities (Non-Runtime)
* **`patch_bellyglow.py`**, **`patch_commentary.py`**, **`patch_crowd.py`**, **`patch_mcp_8088.py`**, **`patch_postflight.py`**, **`patch_proxy_audit_translator.py`**, **`patch_splitviews.py`**, **`patch_starship.py`**, **`patch_starship_falconlegs.py`**, **`patch_starship_legs.py`**, **`prometheus_build.py`** — Historical scene/build patchers (not invoked by customer runtime services).

---

## 4. Verified Progress & Release Milestones

* **v1.2.0 – v1.2.2:** Zero-copy `/dev/shm` MoE staging, Preflight Ruleset 1.0 (`gguf_preflight.py`), dual-stack IPv6/VLAN networking (`bmas_net_manager.sh`), single-slot `-np 1` KV-cache optimization (`55.08 tok/s` on 8 GB RTX 3070 with Ternary-Bonsai-2.5-27B), 3D Cortex Grid, and CPU candlestick ticker.
* **v1.3.0 – v2.1.0:** Cython-compiled Blender 5.1 GPU MCP bridge (`:8088` / `:9876`), automatic VRAM eviction/reload, Smart Proxy GPU shielding, floating CPU `ffmpeg` MP4 previewer (`bmas_media_preview.so`), whole-line `[AUTO-HEAL]` with `compile()` gate, and `bmas_persistent.py` JSON/visual audit hardening.
* **v2.2.0 (`e39dc46`, tag `v2.2.0`):**
  * Added **BMAS Optics Engine v2.2** (`bmas_optics_v22.py`) with multi-pass Cycles View Layer compositing (Holdout, Indirect Only, Cryptomatte), PIL RGBA stacking, `telemetry_sidecar.json`, Resolution Guard, hashed TTS cache, and fail-fast render auditing.
  * Added `/api/workdir`, `/api/multipass/composite`, `/api/multipass/apple_test`, and `/api/multipass/file/<relpath>` routes plus automatic **3-Frame Previews** Multi-Pass viewer.
  * Fixed `count_renders()` `FileNotFoundError` race guard (`_safe_mtime`) and automatic log truncation on MCP reset.
  * Completed full portability scrub across all runtime Python files, UI console headers (`logs/blender_mcp_8088.log`), and reset scripts; added `-g0` + `strip --strip-debug` verifying **`SO_LEAK_COUNT=0`**.
* **v2.2.1 (`1613268`, tag `v2.2.1`):**
  * Hardened `POST /api/workdir` (`Set Dir`) with `_ensure_render_dir_perms()` write-probe validation, safe `0o777` staging (protecting system/home roots), and `_sync_render_dir_env()` syncing `os.environ["BMAS_RENDER_DIR"]` and `bmas_persistent.RENDER_DIR`.
  * Wrapped `send_to_blender()` via `_bmas_wrap_bpy_perms()` so every Async, Preview, Auto-Heal, and Persistent execution automatically injects `os.umask(0)`, live `BMAS_RENDER_DIR`, and post-render `chown(UID, GID)` ownership transfer (verified: Blender outputs now write as invoking user `UID:GID` instead of `root:root`).
  * Validated end-to-end with 3-layer Slate/Brass Ring/Emerald Sphere Async + Persistent 2x run (`Scene passed visual/scene-graph check on pass 1`) and 4-panel Apple Multi-Pass proof.

---

*Copyright (c) 2026 Bare Metal Applied Science LLC. Confidential & Proprietary. All Rights Reserved.*
