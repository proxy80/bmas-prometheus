# BMAS Project Prometheus — Architecture & File Index (v1.3.0)

**Owner:** Bare Metal Applied Science LLC (BMAS)  
**Repo:** `proxy80/bmas-prometheus` (`main`)  
**Standard Install Root:** `$PROMETHEUS_HOME` (`/opt/bmas-prometheus`)

---

## 1. Entry Points & Execution Flow

1. **Main Control Plane (`:5000`)**
   - `launch_prometheus.sh` -> loads `network.env`, selects `venv/bin/python`, launches `prometheus_server.py`.
   - `prometheus_server.py` -> imports compiled `prometheus_pkg/prometheus_core.cpython-312-x86_64-linux-gnu.so`, `gpu_telemetry.py`, `gpu_workers.py`, and `gguf_preflight.py`.
   - Serves the web UI from `index.html`, `gpu_orchestrator_panel.html`, and `demo.html`.
2. **Smart Proxy & Inference Front Door (`:8000` / `:8085`)**
   - `prometheus_proxy.py` -> transparent front door (`:8000`) and control plane (`:8085`) with passive final audit.
   - Routes standard GGUF models to `bin/llama-server` and ternary `PTQ1_0` models to `bin/llama-server-prism`.
3. **Blender 5.1 GPU MCP Bridge (`:8088` / `:9876`) — Upgraded to MCP v2.2.0 (Multi-Pass Compositing)**
   - `blender_mcp_launcher.py` -> loads compiled `prometheus_pkg/blender_mcp_bridge.cpython-312-x86_64-linux-gnu.so`.
   - Evicts `llama-server` on `:8000` to free GPU VRAM, dispatches Cycles CUDA jobs to headless Blender 5.1.1 inside the `blender-mcp` LXC container (`:9876`), and reloads `llama-server` on completion.
   - Shared host/container render mount: `/home/<user>/blender_renders`.

---

## 2. Port & Service Map

| Port / Service | Component | Notes |
| :--- | :--- | :--- |
| `:5000` | `prometheus_server.py` | Main Web Controller & telemetry API |
| `:8000` | `prometheus_proxy.py` / `llama-server` | Active LLM inference front door (evicted during Blender renders) |
| `:8085` | `prometheus_proxy.py` | Smart Proxy control plane |
| `:8088` | `blender-mcp-8088.service` | Blender HTTP MCP bridge & diagnostics UI (`blender_mcp_launcher.py`) |
| `:9876` | `blender-mcp-container.service` | Headless Blender 5.1.1 MCP addon inside `blender-mcp` LXC container (CUDA + CPU hybrid; no OptiX) |

---

## 3. Repository File Map

| File / Directory | Purpose |
| :--- | :--- |
| `prometheus_server.py` | Core Flask/HTTP controller, `/dev/shm` staging, licensing gate, and telemetry endpoints |
| `prometheus_proxy.py` | Smart Proxy (`:8000` / `:8085`) with passive final audit |
| `gpu_telemetry.py` | Per-GPU `nvidia-smi` telemetry & active session discovery |
| `gpu_workers.py` | Multi-GPU worker orchestration |
| `gguf_preflight.py` | Preflight Ruleset 1.0 binary GGUF header auditor |
| `prometheus_pkg/` | Compiled Cython `.so` extensions (`prometheus_core*.so`, `blender_mcp_bridge*.so`) |
| `blender_mcp_launcher.py` | Thin entry-point stub that imports and runs `prometheus_pkg.blender_mcp_bridge` |
| `setup_prometheus_cython.py` | Cython build script (`python3 setup_prometheus_cython.py build_ext --inplace`) |
| `install_prometheus.sh` | v1.3.0 pre-flight check, `venv` setup, `network.env`, and `systemd/` unit template generator |
| `launch_prometheus.sh` | v1.3.0 detached launcher for `prometheus_server.py` |
| `bmas_net_manager.sh` | Dual-stack IPv6/IPv4, multi-NIC, and 802.1Q VLAN manager |
| `bmas_reset_prometheus.sh` | Sterile `lsof` / `pgrep` port & `/dev/shm` process reaper |
| `mcp-reset.sh` | Kills stray `:8088` processes, restarts `blender-mcp-8088.service`, verifies `/api/version` |
| `package_engines.sh` | Packages `bin/llama-server`, `bin/llama-server-prism`, and CUDA `.so` libs into `dist/` |
| `requirements.txt` | Python dependencies for isolated `venv` |
| `index.html`, `demo.html`, `gpu_orchestrator_panel.html` | Control plane UI, interactive sandbox, and GPU panel |
| `README.md` | Customer-facing documentation & GitHub Pages overview |

---

## 4. Cython Build & Release Workflow

1. **Rebuild Cython `.so` extensions:**
   - Run `python3 setup_prometheus_cython.py build_ext --inplace` inside `venv`.
   - Remove temporary `.py` / `.c` build artifacts inside `prometheus_pkg/` so only compiled `.so` binaries remain tracked.
2. **Release & Backup Protocol:**
   - Commit and push updates to GitHub (`git push origin main`) to update the Prometheus page.
   - Verify local repo state with `git status`.
   - Create a timestamped `tar.gz` archive of `prometheus/` and sync it to OneDrive.


---

## 5. BMAS Optics Engine & Blender MCP v2.2.0 Upgrade Notes

- **Multi-Pass View Layer Compositing (`bmas_optics_v22.py`):** Renders isolated transparent RGBA View Layers (`Holdout` + `Indirect Only` + `Cryptomatte` object IDs) and composites them non-destructively via `POST /api/multipass/composite` and `POST /api/multipass/apple_test`.
- **Starship v16 Hardening Suite (4 Built-In Protections):**
  1. Per-frame **Camera & Anchor Telemetry Sidecar JSON** (`world_to_camera_view` projection — zero 2D/3D overlay drift).
  2. **Resolution Guard** (`ensure_resolution`) protecting every composite and FFmpeg pipe.
  3. **Hashed TTS Audio Cache Keys** (`sha256(voice_id|rate|text)`) preventing stale voice clip replay.
  4. **Fail-Fast Render & Stale-Backup Audit** (`verify_render_integrity`).
- **Validated Benchmarks:** GT Car (modular STL islands) -> F-47 -> Starship Flight 16 (`BMAS-FLT16-001`, 180s / 4,320 frames ringside Mars catch) -> Red Apple on Saucer Multi-Pass Proof (`multipass_apple_v22`).
