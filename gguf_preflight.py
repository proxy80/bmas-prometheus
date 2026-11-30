import os
import re
import struct
from pathlib import Path

RULESET_NAME = "BMAS Prometheus Preflight Ruleset"
RULESET_VERSION = "1.0"

_SCALAR_SIZES = {
    0: 1, 1: 1, 2: 2, 3: 2,
    4: 4, 5: 4, 6: 4, 7: 1,
    10: 8, 11: 8, 12: 8,
}

BLOCKED_RUNTIME_PATTERNS = (
    (r"\bstrata\b", "Strata runtime build (external Engram sidecar; incompatible with stock llama-server)"),
    (r"\bmagnitude\b", "Magnitude runtime build (incompatible with stock llama-server)"),
    (r"\bdwarfstar\b|\bds41f\b", "DwarfStar Metal build (not for CUDA llama-server)"),
    (r"(^|[-_.])fp8($|[-_.])", "Native FP8 build (use standard llama.cpp GGUF quants like Q4_K_M / UD-Q4_K_XL)"),
)


def _read_string(f):
    length = struct.unpack("<Q", f.read(8))[0]
    return f.read(length).decode("utf-8", errors="replace")


def _skip_value(f, vtype):
    if vtype in _SCALAR_SIZES:
        f.seek(_SCALAR_SIZES[vtype], os.SEEK_CUR)
    elif vtype == 8:
        length = struct.unpack("<Q", f.read(8))[0]
        f.seek(length, os.SEEK_CUR)
    elif vtype == 9:
        elem_type, count = struct.unpack("<IQ", f.read(12))
        if elem_type in _SCALAR_SIZES:
            f.seek(_SCALAR_SIZES[elem_type] * count, os.SEEK_CUR)
        else:
            for _ in range(count):
                _skip_value(f, elem_type)
    else:
        raise ValueError(f"Unknown GGUF value type: {vtype}")


def read_gguf_header_meta(gguf_path: str) -> dict:
    wanted = {"general.architecture", "general.name", "general.file_type"}
    meta = {}
    with open(gguf_path, "rb") as f:
        if f.read(4) != b"GGUF":
            raise ValueError("Not a valid GGUF file (missing GGUF magic header)")
        _version, _tensor_count, kv_count = struct.unpack("<IQQ", f.read(20))
        for _ in range(kv_count):
            key = _read_string(f)
            vtype = struct.unpack("<I", f.read(4))[0]
            if key in wanted:
                if vtype == 8:
                    meta[key] = _read_string(f)
                elif vtype == 4:
                    meta[key] = struct.unpack("<I", f.read(4))[0]
                else:
                    _skip_value(f, vtype)
                if len(meta) == len(wanted):
                    break
            else:
                _skip_value(f, vtype)
    return meta


def validate_gguf_for_prometheus(gguf_path: str) -> dict:
    path = Path(gguf_path)
    fname_lower = path.name.lower()

    for pattern, reason in BLOCKED_RUNTIME_PATTERNS:
        if re.search(pattern, fname_lower):
            return {
                "compatible": False,
                "engine": None,
                "arch": "unknown",
                "ruleset": RULESET_VERSION,
                "reason": f"[Preflight {RULESET_VERSION}] SKIPPED: {reason}",
            }

    try:
        meta = read_gguf_header_meta(str(path))
    except Exception as exc:
        return {
            "compatible": False,
            "engine": None,
            "arch": "invalid",
            "ruleset": RULESET_VERSION,
            "reason": f"[Preflight {RULESET_VERSION}] Header read failed: {exc}",
        }

    arch = str(meta.get("general.architecture", "")).lower()
    model_name = str(meta.get("general.name", "")).lower()
    combined_id = f"{fname_lower} {model_name}"

    is_v41 = bool(re.search(r"deepseek[-_ ]?v?4\.?1", combined_id))
    if is_v41 and arch == "deepseek4":
        return {
            "compatible": False,
            "engine": None,
            "arch": arch,
            "ruleset": RULESET_VERSION,
            "reason": (
                f"[Preflight {RULESET_VERSION}] SKIPPED: Pre-2026-09-10 DeepSeek V4.1 GGUF detected "
                "(general.architecture='deepseek4'). Pull an upstream 'deepseek41' build."
            ),
        }

    if arch == "deepseek41":
        engram_sidecars = list(path.parent.glob("*engram*.gguf"))
        if engram_sidecars:
            return {
                "compatible": False,
                "engine": None,
                "arch": arch,
                "ruleset": RULESET_VERSION,
                "reason": (
                    f"[Preflight {RULESET_VERSION}] SKIPPED: External Engram sidecar detected "
                    f"({engram_sidecars[0].name}). Stock llama-server requires inline Engram tensors."
                ),
            }
        return {
            "compatible": True,
            "engine": "llama-server",
            "arch": arch,
            "ruleset": RULESET_VERSION,
            "reason": f"[Preflight {RULESET_VERSION}] Verified deepseek41 GGUF — pinned to llama-server (1.1.0-dev).",
        }

    return {
        "compatible": True,
        "engine": "auto",
        "arch": arch or "unknown",
        "ruleset": RULESET_VERSION,
        "reason": f"[Preflight {RULESET_VERSION}] GGUF pre-flight passed.",
    }


if __name__ == "__main__":
    import sys, json
    if len(sys.argv) < 2:
        print(f"{RULESET_NAME} v{RULESET_VERSION}")
        sys.exit(0)
    print(json.dumps(validate_gguf_for_prometheus(sys.argv[1]), indent=2))
