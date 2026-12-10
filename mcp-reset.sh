pkill -f "/home/jeff/blender_mcp_http_8088.py" || true
sudo systemctl daemon-reload
sudo systemctl restart blender-mcp-8088.service
sleep 2
systemctl status blender-mcp-8088.service --no-pager -l
curl -s http://127.0.0.1:8088/api/version && echo ""



