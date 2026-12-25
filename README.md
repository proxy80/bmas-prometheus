[![BMAS Project Prometheus Live Simulation](assets/prometheus_hero.svg)](https://proxy80.github.io/bmas-prometheus/demo.html)

<p align="center"><strong>Click the simulation above to launch the <a href="https://proxy80.github.io/bmas-prometheus/demo.html">Full-Screen Interactive Prometheus Sandbox (demo.html)</a></strong> — test /dev/shm staging, working-dir Auto-Fixer, 8-GPU switching, and the 3D P1–P4 MLP Reactor.</p>

<p align="center">Also see: <a href="#mach-20-shinkansen--local-35b--human-in-the-loop-webgl-benchmark"><strong>Mach 2.0 Shinkansen WebGL Benchmark (bullettrain_v7.html)</strong></a> &amp; <a href="./assets/bullettrain_mach2_banner.svg">Animated SVG Banner</a>.</p>

# BMAS Project Prometheus (`bmas-prometheus`) v1.3.0 — Sovereign Telemetry & Oxmini Copilot
**Cython-Compiled (`.so`) Bare-Metal Mixture-of-Experts (MoE) `/dev/shm` Zero-Copy Orchestrator, PKI/mTLS Gateway & Live Silicon Telemetry Suite**

Engineered by **Bare Metal Applied Science LLC (BMAS)**, Project Prometheus is a commercial-grade bare-metal AI infrastructure appliance built to eliminate storage I/O starvation, orphaned shared-memory locks, and blind inference execution when running large Mixture-of-Experts (MoE) models (`Qwen3.6-35B-A3B`, `Qwen3.8-27B`, `Apodex-1.1-mini`, `Ternary-Bonsai-2.5-27B`, `OLMoE`, `GLM`, `DeepSeek`, `Llama-3.3`) across **AMD (EPYC/Ryzen)**, **Intel (Xeon/Core)**, and **ARM64 (Neoverse/Ampere/Grace)** servers.

---

## 1. Executive Summary: Why Project Prometheus?

Enterprise and sovereign AI teams deploying sparse MoE models on bare-metal or brownfield infrastructure face four recurring operational failures:
1. **Storage I/O Bottlenecks:** Streaming multi-gigabyte expert weights from SSDs, USB arrays, or network shares throttles token velocity and introduces severe latency jitter.
2. **Orphaned `/dev/shm` & Port Locks:** Crashed or hot-swapped inference daemons (`coli`, `vLLM`, `llama-server`) leave zombie processes and locked POSIX shared-memory segments that trigger `OOM` or `Address already in use` failures.
3. **Enterprise & DoD TLS/mTLS Friction:** Air-gapped and regulated enclaves require custom Root CAs and mTLS client keys to pull weights from sovereign MinIO/S3, Azure Blob, GCS, or private HTTPS endpoints—without writing sensitive certificates to persistent disk.
4. **Zero Real-Time Compute Visibility:** Operators lack a unified, low-overhead control plane that ties storage ingress, `/dev/shm` residency, and live CPU/GPU silicon load into a single executive dashboard.

**Project Prometheus** resolves all four at the compiled C-extension level (`prometheus_core.cpython-312-x86_64-linux-gnu.so`).

---

## 2. Core Architectural Capabilities

- **Safe Hardware-Aware `-t` Threads Auto-Tune & Live CPU Cores Candlestick Ticker:** Automatically probes physical CPU cores via `/proc/cpuinfo` and injects a safe `-t` thread count (reserving OS/UI headroom to prevent SMT thread-thrashing on hybrid MoE offloads). Includes a live per-core utilization gauge with adaptive $\sqrt{N}$ matrix scaling (12T workstations up to 256+ core AMD EPYC nodes), a glowing `-t` status pill (`ACTIVE` / `PENDING` / `ENGINE`), and a 45-sample real-time candlestick load ticker.
- **Oxmini AI Copilot (Zero-Config Governance Chat):** Unified, draggable, and resizable floating chat window (with gold `+` full-window toggle) that automatically binds to the active inference port (`:8000` or configured port). Injects live Prometheus host telemetry (`/dev/shm`, GPU VRAM/util, CPU load, `-t`, KV-Cache) into every turn, safely handles reasoning models (`reasoning_content`), and displays live **TTFT (Time To First Token)** and **TPS (Tokens Per Second)** per reply.
- **Live-VRAM Anchored KV-Cache Governor (`F16` / `Q8_0` / `Q4_0`):** Anchors context-window OOM projections to actual live GPU VRAM usage rather than static disk file sizes, preventing false-positive OOM warnings during hybrid CPU/GPU layer offloading.
* **Zero-Copy `/dev/shm` Shared-Memory Staging & Live RAM-Disk Gas Gauge:** Streams quantized MoE weights directly into volatile Linux RAM disk (`/dev/shm/colibri_models`) so inference engines execute at full host DDR memory bandwidth. The top-left SVG gas gauge tracks real-time `/dev/shm` consumption as a percentage of total available RAM-disk capacity (`(Used / Total) × 100`, e.g., `7.2 / 31.3 GB = 23%`), giving operators instant visibility into staging headroom.
* **Self-Healing Auto-Fixer & Pre-Flight Model Auditor (Working-Directory Scoped):** Automatically inspects models discovered inside the operator's configured working directory and resolves deployment blockers before inference launch:
  * **Strict Directory Isolation:** Operates **exclusively** within the user's configured target working path—never scanning, modifying, or touching files outside that directory.
  * **Pre-Flight Integrity Checks:** Audits checkpoints for missing tokenizer artifacts (`tokenizer.json`, `vocab.json`, `tokenizer.model`) and incomplete weight shards, halting cleanly with actionable logs rather than burning compute on broken downloads.
  - **GGUF Compatibility Gatekeeper (Preflight Ruleset 1.0):** Inspects binary GGUF headers in milliseconds (zero weight load) to block incompatible runtime builds (`Strata` external-Engram, `Magnitude`, `DwarfStar` Metal, native `FP8`) and pre-2026-09-10 DeepSeek V4.1 conversions (`general.architecture = deepseek4`), while pinning verified `deepseek41` weights to stock `llama-server` (`1.1.0-dev`).
  * **Automated Dependency & Quantization Pipeline:** Verifies required conversion toolchains (`gguf`, `sentencepiece`, `protobuf`, `tiktoken`), runs background GGUF conversions with live ring-buffered log streaming, and automatically routes `PTQ1_0` ternary models to `llama-server-prism` and standard GGUFs to `llama-server`.
  * **VRAM-Aware Auto-Offloading:** Dynamically calculates GPU layer offloading against live free VRAM so models exceeding single-card memory split cleanly across GPU VRAM and host DDR without OOM crashes.
* **Persistent Default Working Path Lock:** Includes a **Set as default working path** lock under *Model Sourcing & Multi-Protocol Provisioning* (persisted via browser `localStorage`) so operators do not have to re-enter local NVMe/SSD, NFS/Lustre, or S3 paths across sessions.
* **Live Silicon-Reactive 3D P1–P4 MLP Reactor (`100vw × 100vh`) & 8-Slot Multi-GPU Telemetry HUD:**
  * **8-Slot Multi-GPU Bank (`GPU0`–`GPU7`):** Queries `nvidia-smi` via `/api/gpus` to display up to 8 GPU slots in the top-left of the full-screen reactor. Detected cards illuminate with live status LEDs (green/amber) and model names (e.g., RTX 3070, 4090, 5090, H100/B200) while empty slots render greyed out to indicate multi-card expansion capacity. Clicking any active GPU switches the live P4 telemetry panel to that specific card.
  * **P1 – Storage & Host DDR Bus:** Tracks active memory tier (`HYBRID_VRAM_SHM`) and available host DDR headroom.
  * **P2 – Volatile `/dev/shm` Ring:** Monitors real-time `/dev/shm` capacity, utilization percentage, and resident MoE model count.
  * **P3 – MoE Routing & CPU Flux:** Driven by real-time `/proc/stat` CPU utilization deltas—cruises in calm cyan at idle and automatically surges into gold/white plasma flux (`40%–100%` load) during active prompt generation.
  * **P4 – GPU Silicon & Port Hygiene:** Streams per-GPU utilization (`%`), VRAM allocation (`MB`), thermal telemetry (`°C`), target port binding, and zombie process counts.
  * Click the gold **`+`** control on the MLP card to launch the interactive full-screen (`100vw × 100vh`) 3D reactor with pointer-drag orbit and live 4-plane HUD.
* **1440p / Multi-Resolution Auto-Fit Control Plane & Live Hardware Profile Bar:** Viewport-locked `100vh` 3-column grid automatically adapts across 1080p, 1440p, and 4K displays with independent internal column scrolling and zero outer page overflow. A persistent bottom-center **Live Hardware Profile** strip continuously reports host CPU topology, detected GPU silicon, and total system memory alongside the bottom-right Multi-NIC / 802.1Q VLAN telemetry drawer.
* **80% Viewport PKI / mTLS Volatile Trust Vault:** Injects PEM Root/Server CA bundles and optional mTLS client keys directly into `/dev/shm/.bmas_secure/` (`chmod 600`) with automatic environment export (`AWS_CA_BUNDLE`, `REQUESTS_CA_BUNDLE`, `SSL_CERT_FILE`). Keys never touch persistent storage and purge automatically on reboot.
* **Multi-Protocol MoE Ingestion:** Supports Local NVMe/SSD/USB, NFS/Lustre/BeeGFS/Spectrum Scale mounts, AWS S3 / Sovereign MinIO (`s3://`), Azure Blob, Google Cloud Storage, and Hugging Face / HTTPS endpoints.
* **Sterile `lsof` & `pgrep` Process Reaper (`bmas_reset_prometheus.sh`):** Audits active TCP port bindings and purges orphaned inference processes before staging or hot-swapping models.
* **Zero-Dead-Space Telemetry & 64 KB Ring-Buffered Logs:** Full-height Colibrì Engine Stream (`/tmp/colibri.log`) with automatic 64 KB ring-log capping to prevent SSH TTY lockups and browser DOM freezes during multi-week uptime.
* **Enterprise Security, Licensing & Executive Reporting:** Built-in **Console Lock**, hardware-bound **Commercial Node License** gate, and **1-Click BMAS Executive Landscape PDF Audit Report** exporting a timestamped, STAR-formatted compliance and hardware audit via `@media print`.

### Supported Hardware & Platforms

| Platform / Hardware | Status | Notes |
| :--- | :--- | :--- |
| **NVIDIA GPUs (All CUDA Series: RTX 30/40/50, L40S, A100, H100, B200)** | **Supported (1–8 GPUs)** | Full `nvidia-smi` telemetry (`/api/gpus`), CUDA acceleration, VRAM-aware layer auto-offload, and 8-slot P1–P4 Reactor HUD. |
| **Linux Host CPUs & DDR (AMD EPYC/Ryzen, Intel Xeon/Core, ARM64)** | **Supported** | Zero-copy `/dev/shm` staging, `/proc/stat` CPU flux, and host RAM offloading on RHEL 9, Rocky Linux 9, and Ubuntu LTS. |
| **AMD GPUs (ROCm / Unified Memory APUs)** | **Not Yet Supported** | Host AMD CPUs and `/dev/shm` work fully; AMD GPU telemetry/offload requires a future `amd-smi`/ROCm backend. |
| **Apple Silicon / macOS Unified Memory** | **Not Supported** | Linux bare-metal only (requires `/dev/shm`, `/proc/stat`, `systemd`, and Linux ELF `.so` runtime). |

## 3. Quick Start & Deployment

### Prerequisites
- Linux host (Ubuntu 22.04/24.04, Rocky Linux 9, RHEL 9) on `x86_64` or `aarch64`
- Python 3.10+ with `flask` installed
- `lsof`, `du`, `df`, and `coli` (Colibrì MoE runtime) in `$PATH`
- Optional cloud CLI tools depending on protocol: `s5cmd` / `aws` (S3/MinIO), `azcopy` (Azure), `gsutil` (GCS), `hf` / `wget` (HTTP/HF)

### Launch the Detached Control Plane

    cd ~/bmas_ai/prometheus
    ./launch_prometheus.sh

Open your browser to:

    http://<host-ip>:5000

---

## 4. Custom Ports & Multi-Instance Deployment

By default, Prometheus binds the **Web Controller** to **TCP `:5000`** and targets the **Inference Engine** on **TCP `:8000`**.

### Override Ports via Environment Variables (`./launch_prometheus.sh`)

    cd ~/bmas_ai/prometheus
    BMAS_CONTROLLER_PORT=5050 BMAS_ENGINE_PORT=8080 ./launch_prometheus.sh

### Override Ports via CLI Flags (`prometheus_server.py`)

    cd ~/bmas_ai/prometheus
    python3 prometheus_server.py --host 0.0.0.0 --port 5050 --engine-port 8080

### Live Engine Port Adjustment
- Update the **Engine Port** field inside the **Environment Status** panel on the dashboard to switch the target inference port without restarting the controller.

---

## 5. Commercial Licensing & Enterprise Support

Project Prometheus core orchestration and telemetry routines are compiled into a stripped ELF shared object (`prometheus_core.so`) with hardware-bound node licensing.

- **Commercial Node License:** `$499` per node (includes 365-day activation key bound to host Hardware Node Fingerprint `BMAS-XXXX-XXXX-XXXX`).
- **Annual Maintenance & Updates:** `$180 / year`.
- **Activation & Procurement:** Launch the controller, copy your **Hardware Node Fingerprint** from the license gate, and contact **Bare Metal Applied Science LLC** (`jefferson@baremetalappliedscience.com` | `baremetalappliedscience.com`).

---

*Copyright (c) 2026 Bare Metal Applied Science LLC. Confidential & Proprietary. All Rights Reserved.*

## Enterprise Pre-Flight & DISA STIG FAQ (Bare-Metal Deployment)

* **Recommended Hardware & OS Baseline:** Deploy on `x86_64` bare-metal servers with AVX2 CPU support, sufficient system RAM for your target model footprint, an NVIDIA GPU where CUDA/NVENC acceleration is desired, and an enterprise Linux distribution such as **RHEL 9** or **Rocky Linux 9** (or Ubuntu LTS on workstations/lab nodes).
* **Isolated `venv` & Air-Gapped Offline Wheelhouses:** To stay compliant with PEP 668 on modern Linux distributions, `install_prometheus.sh` provisions an isolated Python virtual environment (`venv`) rather than mutating system `site-packages`. For air-gapped or disconnected environments, pre-stage Python wheels and pass `--wheels-dir /path/to/wheels` so installation runs strictly offline (`--no-index`).
* **Standard `/opt/bmas-prometheus` Deployment & `PROMETHEUS_HOME`:** Standardize enterprise installations under `/opt/bmas-prometheus`. All scripts dynamically resolve `PROMETHEUS_HOME` (falling back to `BMAS_HOME` and then the script directory), avoiding hardcoded user home paths.
* **RHEL 9 / Rocky 9 & `glibc 2.34` Compatibility:** RHEL 9 and Rocky Linux 9 ship with `glibc 2.34`. Pre-built `.so` shared libraries must be built against a compatible `glibc` baseline (`<= 2.34` when targeting RHEL 9 / Rocky 9) or compiled directly on the target host via `setup.py` / Cython.
* **SELinux `Enforcing` & `fapolicyd` Allowlisting:** On STIG-hardened hosts running SELinux in `Enforcing` mode or `fapolicyd` application allowlisting, default policies may block execution from custom directories. Label `/opt/bmas-prometheus` with `semanage fcontext` / `restorecon`, configure required booleans via `setsebool -P`, and register trusted paths/binaries with `fapolicyd-cli`.
* **`systemd` Service Sandboxing (No `root` / No `chroot`):** Run Project Prometheus under a dedicated non-privileged service account using a `systemd` unit hardened with `User=`/`Group=`, `NoNewPrivileges=yes`, `ProtectSystem=strict`, `ProtectHome=yes`, `PrivateTmp=yes`, `PrivateDevices=yes`, and explicit `ReadWritePaths=` scoped only to required state/log/license paths—without running as `root` or relying on legacy `chroot` jails.

### What is the Auto-Fixer? Is it an AI Agent?
**No.** The BMAS Auto-Fixer is **100% deterministic, non-AI systems code**—not an LLM, not an autonomous agent, and it makes zero external API calls.

It is a bounded, auditable preflight remediator governed by **Preflight Ruleset 1.0**. When triggered, it performs strict, predictable bare-metal hygiene:
- **Process & Port Recovery:** Safely terminates orphaned/zombie inference processes (`llama-server`, `llama-server-prism`) holding onto VRAM or locking inference ports.
- **Memory Reclamation:** Clears stale or aborted model allocations in `/dev/shm` so zero-copy staging starts with clean RAM headroom.
- **Runtime Validation:** Verifies GGUF compatibility, permissions, and deterministic engine flags (such as single-slot `-np 1` KV-cache sizing) before launch.

It never improvises, never rewrites configuration files unpredictably, and never executes outside its hard-coded remediation scope.

## Multi-Home NIC, 802.1Q VLAN, IPv6 & DHCP Administration

Project Prometheus v1.2.0 supports dual-stack IPv6/IPv4 (`::`) across multi-homed servers with multiple NICs and 802.1Q VLANs. To preserve non-root `systemd` / DISA STIG sandboxing, privileged host network changes (adding VLANs, toggling DHCP) are performed via the console admin utility, while live interface/VLAN/subnet visibility and runtime port adjustments are available directly in the Web UI.

### 1. Install-Time Network Setup (Console)
* **Default Dual-Stack Install:** Binds to `::` (IPv6 + IPv4 across all NICs and VLANs) and writes `$PROMETHEUS_HOME/network.env`:
```bash
sudo ./install_prometheus.sh
```
* **Pin to a Specific Management NIC/VLAN IP:**
```bash
sudo ./install_prometheus.sh --bind-host 10.20.30.10
# or IPv6:
sudo ./install_prometheus.sh --bind-host fd00:20:30::10
```
* **Interactive VLAN & DHCP Setup During Install:**
```bash
sudo ./install_prometheus.sh --configure-network
```

### 2. Post-Install VLAN, IPv6 & DHCP Management (Console)
Run the idempotent network manager anytime after installation (auto-detects **NetworkManager / `nmcli`** on RHEL 9 / Rocky 9 and **Netplan** on Ubuntu):
```bash
sudo /opt/bmas-prometheus/bmas_net_manager.sh
```
From the menu, administrators can:
1. **Add 802.1Q VLAN Interface:** Select a physical parent NIC, enter a VLAN ID (`1-4094`), and choose `dhcp`, `static`, or `disabled` independently for IPv4 and IPv6.
2. **Remove BMAS-Managed VLAN Interface:** Cleanly delete previously added VLANs.
3. **Update Bind Host & Ports:** Switch between `::` (all NICs/VLANs), `0.0.0.0` (IPv4 only), or a specific management IP in `network.env`.
4. **Audit Active Interfaces:** Run `./bmas_net_manager.sh --status` (no root required) to inspect all NICs, VLANs, and IPv4/IPv6 addresses.

### 3. Live Web UI & API Visibility
* **Live Multi-Home & VLAN Drawer:** Click the **NET: X NICs | Y VLANs** button in the bottom-right corner of the Web UI to view all active NICs, 802.1Q VLAN IDs, IPv4/IPv6 CIDR subnets, and `DHCP` vs `STATIC` status. Newly added VLANs and DHCP leases appear automatically every 5 seconds without restarting Prometheus.
* **Accessing over IPv6:** Wrap IPv6 addresses in brackets—e.g. `http://[fd00:20:30::10]:5000`.
* **Live Engine Port Switching:** Update the **Engine Port** field in the Web UI Environment Status panel without restarting the controller.
* **REST Telemetry Endpoint:** Query `GET /api/network/interfaces` for live JSON status of all host NICs, VLANs, subnets, and DHCP flags.

## v1.2 UI & Telemetry Enhancements
* **Full 5-Digit Engine Port Support (`1024–65535`):** Expanded the live port selector beyond 4 digits while preserving `8000` as the default, enabling high-port dynamic binding (e.g., `32000`, `50000`) with automatic port availability detection.
* **Operator-Safe Launch Gating & Boot Pulse:** Added a subtle ready-to-boot oscillation on the **Boot Engine** trigger when a model is staged in RAM, while locking and graying out all **Open Colibrì Web** buttons until the backend confirms the engine is actively listening on the target port.
* **Single-Bar Thermal Capacity Gauge:** Integrated a linear blue-to-red capacity meter directly below **Model Sourcing & Multi-Protocol** tracking live `/dev/shm` resident RAM utilization (`%` and `GB` usage) without altering the core dashboard layout.
* **Dynamic Weight Size Sorting:** Added an ascending/descending (`Small → Large` / `Large → Small`) sort toggle on scanned model directories by actual file size for faster model staging and sanity checks.
* **Live Active MoE I/O Telemetry Fix:** Resolved an SVG DOM rendering bug (`.textContent` vs. `.innerText`) so live `/proc/diskstats` `READ` and `WRITE` throughput (`MB/s`) from `/api/io_metrics` updates in real time during active inference and disk staging.

### v1.2.1 Live Compute Flux (TFLOPS / PFLOPS) & VRAM Optimization
* **Live Compute Flux Telemetry (TFLOPS / PFLOPS):** Real-time estimated FP16 Tensor compute gauge (`Active / Peak`) integrated into both the **main dashboard** (directly beneath Capacity Load) and the **Full-Screen P1–P4 3D MLP Reactor** (P4 GPU HUD). Automatically detects the active NVIDIA GPU via `nvidia-smi` and scales seamlessly from **TFLOPS** (RTX 30/40/50 series, A100, L40S) to **PFLOPS** (H100/H200, B100/B200, GB200/GB300).
* **Single-Slot KV-Cache Enforcement (`-np 1`):** Applied across both GGUF launch paths (`llama-server` and `llama-server-prism`), reducing KV-cache VRAM overhead by **75%** versus the default 4-slot allocation—unlocking higher GPU layer offloading and **2×+ token velocity** on constrained VRAM GPUs (e.g., 27B ternary models on 8 GB RTX 3070).
- **Dual-Engine Multi-Family Weight Support (`llama.cpp` + `llama-server-prism`):** Automatically routes standard GGUF dense/MoE weights (`Qwen`, `Llama`, `Apodex-1.1-mini`, `OLMoE`, `DeepSeek`, `GLM`) to `llama-server` and 1-bit/ternary `PTQ1_0` models (`Ternary-Bonsai-2.5-27B`) to `llama-server-prism`, allowing mixed model families to run seamlessly from a single control plane.
- **Full-Screen KV-Cache Governor (`256K` Tier & Smart Reset):** Interactive full-screen context-window governor (persisted via `.kv_governor.json`) supporting tiers up to **256K** with deterministic smart-reset recovery and consolidated header controls.

## 3D Cortex Grid & Power Magnification

The **Cortex MoE / Dense Grid** provides real-time WebGL telemetry for both **Colibrì MoE** (`/experts`) and **`llama.cpp` Dense GGUF** (`/props` & `/slots`) engines:

- **Live `⚡ KV Layer` Cache & Reuse Map (`llama.cpp` / `llama-server-prism`):** Toggleable 3D KV-cache visualizer mapped across the active context window (`0` to `n_ctx`) using live `/slots` telemetry (`n_prompt_tokens`, `n_prompt_tokens_cache`, `n_ctx`).
  - **Electric Violet Slab (`CACHED HIT`):** Latched recycled KV prefix pulled directly from VRAM without recomputing prefill.
  - **Hot Red / Orange Frontier (`NEW KV WRITTEN` / `ACTIVE PREFILL`):** Newly computed KV tokens along the leading edge.
  - **Flat Teal Grid (`FREE VRAM CAPACITY`):** Unallocated context headroom.
  - **Engine Isolation Guard:** Automatically hides the `⚡ KV Layer` toggle and clears stale `/slots` state when switching to **Colibrì MoE** engines.

- **Power Scale (`1x | 2x | 4x | 8x`):** Multiplies vertical pylon elevation and thermal gradient intensity (`blue → cyan → gold → orange → crimson`) with a `2.2×` soft ceiling so sparse or low-intensity routing activity on wide grids (up to `40L × 256E`) remains readable without viewport clipping.
- **Pause & Inspect:** Freeze the live 3D wave mid-pass (`⏸ Pause`) to orbit, zoom, and inspect per-layer / per-expert or per-head tooltips.
- **Clean Slate / Full Heat:** Zero out the visual baseline (`↻ Clean Slate`) to isolate routing deltas for a single prompt, or toggle `↺ Full Heat` to restore cumulative session telemetry.
- **Colibrì `hits` Bitmask Support:** Automatically decodes 1-bit-per-expert `hits` bitmasks when native 6-bit `map` heat is unpopulated (e.g., `qwen3.6-colibri`).
- **Orientation Controls:** Includes `⌖ Reset View`, world-space origin axes, and a synchronized bottom-right 3D XYZ gizmo.

---

## Live 1-Shot Code-Gen Showcase: Relativistic Black Hole (`Gargantua`)

Demonstrated locally on an **8 GB NVIDIA RTX 3070 with BMAS GPU Unlock (80 TFLOPS)** running **`Qwen4-35B-A3B-UD-Q4_K_M` (`32.8 GB`)** via **Direct Run I/O streaming** (`128K Q4_0` KV-Cache, `6.7 / 8.0 GB` VRAM, `~16.4 tok/s`, zero OOM).

In a single local prompt, Prometheus generated a self-contained Three.js + GLSL ray-marched Schwarzschild black hole (`blackhole.html`) featuring gravitational light bending, Keplerian accretion disk shear, relativistic Doppler beaming, procedural starfield, and live **Spin (`a*`) / Glow Intensity / Disk Brightness** controls.

[![Gargantua — Relativistic Black Hole generated locally on RTX 3070 via BMAS Prometheus](assets/gargantua_demo.svg)](https://proxy80.github.io/bmas-prometheus/blackhole.html)

*Click the animated SVG above to launch the live interactive WebGL shader (`blackhole.html`) via GitHub Pages.*

## Case Study: 27B-Class Local Inference on 8 GB VRAM (55.08 tok/s)

Most local LLM deployments hit a wall when a 27B-class model triggers a silent PCIe spill into system DDR4 RAM, collapsing throughput to ~3–4 tok/s. **BMAS Prometheus** eliminates this trap with a unified, hardware-agnostic pre-launch tuner (`_auto_ngl_args` + `_kv_engine_args`) that queries live aggregate VRAM across **1–8 NVIDIA GPUs**, enforces Flash Attention (`-fa on`), pins physical CPU threads (`-t 5`), and dynamically steps down KV-cache precision (`Q8_0`/`Q4_0`) before ever surrendering `-ngl 99`.

![BMAS Prometheus 27B GPU Benchmark Comparison](docs/assets/bmas_gpu_comparison.svg)

### Verified Benchmark Summary (27B-Class Models)

| Hardware Configuration | VRAM | Decode Speed | Prompt Eval | Approx. Hardware Cost |
| :--- | :--- | :--- | :--- | :--- |
| **BMAS Patched RTX 3070** (`Ternary-Bonsai-2.5-27B` `PTQ1_0`, `-t 5`) | **8 GB GDDR6** | **55.08 tok/s** | **158.26 tok/s** | Existing workstation ($0 upgrade) |
| **Unpatched RTX 3070** (Baseline PCIe Spill to DDR4) | 8 GB GDDR6 | 3.80 tok/s | — | Existing workstation |
| **2× Tesla P100** (Stock `llama.cpp`, 27B-class) | 32 GB HBM2 | ~17.50 tok/s | ~101–119 tok/s | ~$350–$600 |
| **2× Tesla P100** (Custom Pascal-patched fork) | 32 GB HBM2 | ~32.60 tok/s | ~101–119 tok/s | ~$350–$600 |
| **RTX 3090** (Standard `llama.cpp`, 27B-class) | 24 GB GDDR6X | ~41.30 tok/s | ~767 tok/s | ~$1,445 |
| **RTX 5090** (`Qwen3.8-27B` `Q4_K_M`, 4K ctx) | 32 GB GDDR7 | ~59–75 tok/s | ~2,800+ tok/s | $2,000 MSRP / $6,000+ street |

### Live VRAM Budget & Thread Auto-Tuner Telemetry

![BMAS Prometheus VRAM Allocation and Thread Telemetry](docs/assets/bmas_vram_thread_telemetry.svg)

- **14.5× Speedup on Existing Silicon:** Locking `Ternary-Bonsai-2.5-27B-PTQ1_0.gguf` (`5,717 MiB`) inside GDDR6 (`7,362 / 8,192 MiB` used) boosted sustained generation from **3.80 tok/s** to **55.08 tok/s** across 511 tokens (`9.3s`) with zero graph reallocations.
- **Zero Hardware Lock-In (1–8 GPUs):** Prometheus sums free VRAM across all visible GPUs (`CUDA_VISIBLE_DEVICES`-aware). On 8 GB cards it protects against spills automatically; on 24 GB–32 GB cards (RTX 3090/4090/5090) or multi-GPU A100/H100/B200 rigs it steps out of the way and unlocks full `FP16` long-context headroom.
- **Honest Capacity Trade-Off:** 32 GB cards retain the advantage for full 4-bit (`Q4_K_M`) 27B+ weights at 64K–128K context entirely in VRAM. For larger models exceeding local VRAM (e.g., `15.7 GB`–`20.7 GB` GGUFs), Prometheus automatically transitions to `/dev/shm`-staged hybrid GPU+RAM execution.

## Live Showcase #2: Yiheyuan · Kunming Lake (`Summer Palace`)
**[Launch Live Demo](https://proxy80.github.io/bmas-prometheus/summer_palace.html)** · **File:** `summer_palace.html` (Single-file ES Module · Three.js / WebGL / GLSL / Web Audio API)

Built as a second demonstration alongside **Gargantua** to show how a model engine can be used to architect, debug, and iteratively refine a complete, real-time 3D environment from scratch—combining custom shaders, astronomical math, instanced foliage, and procedural audio in a single HTML file with zero build step.

### Key Technical Highlights
- **Real-Time Astronomical Ephemeris (2026–2030):** Calculates solar, lunar, and planetary positions (Venus, Mars, Jupiter, Saturn) for Beijing (`39.9999°N, 116.2755°E`, UTC+8) with horizon-occluded sky rendering, accurate lunar phases, a 1,000-object trackable star/cluster catalog, J2000 constellation lines, mythological silhouettes, and a live RA/Dec celestial grid with N/S/E/W horizon markers.
- **Custom GLSL Water & Atmosphere:** Multi-octave traveling wind ripples and Gerstner swells with sun/moon specular glitter, lantern reflections, shoreline foam, and drifting mist planes.
- **Instanced Garden & Wildlife:** 4,800 wind-reactive grass blades, weeping willows, 32 cherry blossom trees with 600 drifting petals, bamboo groves, lotus blossoms, Taihu scholar's rocks, bobbing wooden boats, and up to 80 articulated butterflies.
- **Camera & Interactive HUD:** Launches into a guided cinema-drone flyby tour and switches seamlessly into a 400 ft-capped Free-Roam Drone Mode (`WASD` + `E/Q` + free mouse look), complete with hover tooltips, click-to-pin SVG leader-line callouts, and a minimizable HUD (`H` key).
- **Procedural Web Audio Engine:** Real-time synthesized wind, water lapping, and an extensible pentatonic Music Box / wind-chime generator that scales with wind strength.

### Running Locally
Open `summer_palace.html` directly in any modern WebGL-enabled browser (or serve via `python3 -m http.server`).

## Mach 2.0 Shinkansen — Local 35B + Human-in-the-Loop WebGL Benchmark

[![Mach 2.0 Shinkansen Banner](./assets/bullettrain_mach2_banner.svg)](https://proxy80.github.io/bmas-prometheus/bullettrain_v8.html)

Built on a bare-metal **NVIDIA RTX 3070 (8 GB VRAM)** using **Prometheus** running **Qwen4-35B** behind our transparent **Smart Proxy (`:8000` front door / `:8085` control plane)**—then refined through human-in-the-loop engineering.

- **Live Single-File WebGL Simulation:** [`bullettrain_v8.html` (Launch Live Demo)](https://proxy80.github.io/bmas-prometheus/bullettrain_v8.html)
- **What Qwen4-35B + Smart Proxy Generated:** Full 20-mile closed-loop spline viaduct, procedural smoke/mist billboards, Web Audio API speed-of-sound acoustic delay (`343 m/s`) for sonic booms and lightning, Fresnel lake shader, and 4 dynamic cameras—verified through the Smart Proxy static syntax gate.
- **What Human Engineering Refined:** Fixed runtime WebGL `InstancedMesh` binding, flipped forward train kinematics, built the continuous Mach 1–2 crushed-air bow cushion, added night forward spotlights, carved a clean mountain-pass corridor, and upgraded the viaduct to a 3D textured concrete deck with ballast, sleepers, and wheel-aligned steel rails.

---

**Estimated Capacity (Single 8-GPU License):** On a reference bare-metal node equipped with 8× NVIDIA RTX 5090 GPUs (256 GB aggregate VRAM) running a 35B-class hybrid-attention model, a single Prometheus license is estimated to support up to 1M-token context windows and roughly 50–100 concurrent active API connections (typically serving 500–1,000 organizational seats under standard staggered workloads). Actual throughput and concurrency depend on quantization, active context length, and prefix caching. For high-availability (N+1) or larger seat counts, multiple 8-GPU nodes can be scaled horizontally behind a standard load balancer.

---

## Blender 5.1 GPU MCP Bridge (`:8088` / `:9876`) — New in v1.3.0

Project Prometheus `v1.3.0` adds a Cython-compiled Blender 5.1 Cycles CUDA bridge (`prometheus_pkg/blender_mcp_bridge.cpython-312-x86_64-linux-gnu.so`) with automatic VRAM orchestration:

- **Automatic VRAM Eviction & Reload:** When a Blender GPU render starts on `:8088`, Prometheus evicts the active `llama-server` on `:8000` to free GPU VRAM for Cycles CUDA rendering, then reloads the inference engine automatically on completion.
- **Headless LXC Render Runtime (`:9876`):** Runs Blender 5.1.1 inside an NVIDIA-enabled LXC container (`blender-mcp`) with a shared host/container render mount (`/home/<user>/blender_renders`) and built-in Blender 5.1/CUDA sanitizers.
- **Built-In Diagnostics:** Click **Run Diagnostics** in the `:8088` UI to verify `systemd` services, GPU VRAM, LXC CUDA runtime, `:9876` responsiveness, and a 1-frame CUDA hybrid smoke test.
- **Smart Proxy (`:8085`) GPU Protection & Multi-GPU Auto-Recommend:** On multi-GPU nodes (GPUs `0–7`), `:8088` queries `:8085/api/proxy/status` to automatically shield the active Smart Proxy / Audit GPU and recommend all remaining idle GPUs as a parallel Cycles render pool—zero VRAM eviction and zero interruption to LLM inference or passive code-correction.
- **Classroom & Lab Text-to-Video Workflow (1080p → 4K):** Extends Prometheus from text-only chat into a full text-to-3D-to-video appliance. Students and teams generate 1080p Cycles/EEVEE clips, preview and mux audio into MP4 on the CPU without GPU contention, and export clean 1080p masters ready for external 4K upscaling (scaling to 60–90+ concurrent students across 2–3 classrooms on an 8-GPU node).

### Installing the Blender MCP Services
After running `./install_prometheus.sh`:
```bash
sudo cp /opt/bmas-prometheus/systemd/blender-mcp-*.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now blender-mcp-container.service blender-mcp-8088.service
curl -s http://127.0.0.1:8088/api/version
```

### Floating Live Media, Audio Mux & MP4 Previewer (`:5000` -> `:8088`)
The **BMAS Blender MCP Console v2.1** (`:8088`) integrates a Cython-compiled media previewer (`bmas_media_preview.cpython-312-x86_64-linux-gnu.so`) served via Prometheus (`:5000/api/preview/*`):

- **Zero-GPU-Impact Rolling MP4 Stitch:** Compiles rendered `.png`/`.jpg` frames into `live_preview.mp4` on the CPU (`ffmpeg -preset ultrafast` with atomic `os.replace`) while the GPU continues Cycles rendering uninterrupted.
- **Auto-Detected Active Job & Manual Override:** Automatically detects the active render directory under `~/blender_renders` (overridable via `BMAS_RENDERS_ROOT`) and supports `.png`, `.jpg`, `.gif`, and `.mp4` playback in a draggable, resizable, fullscreen-capable window.
- **Audio Muxing, Export & Download:** Automatically detects `.wav`/`.mp3`/`.m4a`/`.aac` tracks in the working directory for one-click AAC muxing, server-side **Export MP4** to custom archive paths, and direct browser **Download**.
- **Preflight Dependency:** Requires `ffmpeg` on the host (`install_prometheus.sh` automatically checks for `ffmpeg` during installation).

### 2026-12-13 — Blender MCP Auto-Heal & Persistent Visual Audit Hardening
- **Whole-Line `[AUTO-HEAL]` + Syntax Gate (`blender_mcp_http_8088.py`):** Replaced raw mid-line `code.replace()` with whole-line matching and a `compile()` syntax gate to prevent duplicated token tails and broken Python from reaching Blender.
- **Persistent Critique Hardening (`bmas_persistent.py`):** Switched JSON extraction from greedy regex to `json.JSONDecoder().raw_decode()` to eliminate `Extra data` critique skips, and added whole-line matching + `compile()` validation for visual-audit patches.
- **Dynamic CME Pipeline (`scene_mercury_sun_v8b.py`):** Added staggered NURBS/Bezier `bevel_factor` animation for erupting solar plasma loops; verified `lfm3-vl:latest` CPU-only visual audit integration.
- **Binaries Rebuilt:** Recompiled Cython `.so` artifacts via `setup_prometheus_cython.py`.


---

## BMAS Optics Engine & Blender MCP v2.2 (Multi-Pass Compositing)

Upgraded from MCP v2.1 to **v2.2.0** following the **GT Car -> F-47 -> Starship Flight 16 (`BMAS-FLT16-001`, 180s / 4,320 frames)** headless Blender 5.1 benchmark run:

- **Multi-Pass View Layer Compositing (`bmas_optics_v22.py`):** Splits scenes into independent transparent RGBA layers (Stage, Props, Hero STL islands, Volumetrics) using Blender Cycles **Holdout**, **Indirect Only** shadow/light bounce, and **Cryptomatte** object IDs—allowing single-object relighting, swaps, or 2D overlay tweaks in seconds without full-scene GPU re-renders.
- **9-Rule STL Ingestion & GPL-Safe Shim:** Preserves proprietary Cython logic outside Blender's GPL process via the `:8088` -> `:9876` thin bridge.
- **Production Hardening (v2.2):** Per-frame Camera & Anchor Telemetry Sidecar JSON, automatic FFmpeg/compositor Resolution Guard, SHA-256 hashed TTS voice cache keys, and fail-fast render/stale-backup integrity verification.
- **Built-In Multi-Pass Verification:** One-click `POST /api/multipass/apple_test` renders 3 isolated layers (Walnut Table, Porcelain Saucer, procedural grain-textured Red Apple) + `telemetry_sidecar.json` + 4-panel proof sheet (`apple_multipass_proof.jpg`).
