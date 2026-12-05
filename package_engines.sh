#!/usr/bin/env bash
set -e

STAGE_DIR="/tmp/bmas_engines_stage_$(date +%s)"
OUT_TAR="dist/bmas-prometheus-v1.3.0-cuda-engines-x86_64.tar.gz"

mkdir -p "$STAGE_DIR/bin" "$STAGE_DIR/lib" dist

cp -f bin/llama-server "$STAGE_DIR/bin/"
cp -f bin/llama-server-prism "$STAGE_DIR/bin/"
cp -f .llama_build/build/bin/*.so* "$STAGE_DIR/lib/" 2>/dev/null || true
cp -f .llama_prism_build/build/bin/*.so* "$STAGE_DIR/lib/" 2>/dev/null || true

tar -czf "$OUT_TAR" -C "$STAGE_DIR" .
sha256sum "$OUT_TAR" > "${OUT_TAR}.sha256"

echo "=== PACKAGE COMPLETE ==="
ls -lh "$OUT_TAR" "${OUT_TAR}.sha256"
