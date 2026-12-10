#!/usr/bin/env python3
"""Bare Metal Applied Science LLC - Prometheus v1.3.0 Blender MCP :8088 Launcher"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import prometheus_pkg.blender_mcp_bridge as bridge

if __name__ == "__main__":
    if hasattr(bridge, "main"):
        bridge.main()
