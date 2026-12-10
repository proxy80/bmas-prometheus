#!/usr/bin/env bash
set -e
pkill -f "blender_mcp_(launcher|http_8088)\.py" || true
sudo systemctl daemon-reload
sudo systemctl restart blender-mcp-8088.service
sleep 2
systemctl status blender-mcp-8088.service --no-pager -l
curl -s http://127.0.0.1:8088/api/version && echo ""
