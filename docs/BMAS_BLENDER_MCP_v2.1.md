THEME: STL INGESTION & PROCEDURAL VFX (HEADLESS BLENDER 3.6 / 4.x / 5.1 BPY STANDARD — BMAS MCP v2.1)
1. CONTEXT-SAFE IMPORT: temp_override, wm.stl_import / import_mesh.stl fallback, diff/link, join.
2. MESH CLEANUP, NORMALIZATION & AXIS VERIFICATION: remove_doubles, normals, scale, flip_z, (cx, cy, min_z), smooth shading.
3. HIERARCHICAL RIGGING, PIVOTS & MECHANICAL ACTUATION: Empty plume pivots, isolated child VFX, matrix rotations, gimbal/flap/chopstick actuation.
4. PROPULSION, WIND PHYSICS & THERMAL SHADERS: AgX + FOG_GLOW, wind-bent plumes, 4D Voronoi/Noise re-entry + cool-down.
5. VOLUMETRICS, SMOKE & CAMERA-CLEARANCE CULLING: QUADRATIC_SPHERE x Noise volumes, camera-clearance culling.
6. MODULAR AIRFRAME / SPACECRAFT & PROCEDURAL PROPS: proportional bays, missile fins, Pad 39A / horizon props.
7. MULTI-CAMERA CINEMATOGRAPHY, PiP & D16 AI GUIDANCE: Saturn V cuts, 640x360 PiP, D16 state + dual-voice audio.
8. HUD & WATERMARK COMPOSITING: PIL telemetry HUD, draw.textbbox() auto-right-aligned plain text.
9. HEADLESS MCP, BATCH RESUME & PERMISSIONS HYGIENE: 0o666 modes, frame_end clamp, TEST_FRAMES, >10 KB resume.
