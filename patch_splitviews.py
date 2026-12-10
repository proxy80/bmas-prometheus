#!/usr/bin/env python3
"""patch_splitviews.py — fix PIP/catch camera framing:
1. PIP windows show the WHOLE rocket (bigger fitDist margin, no crop factors)
2. Booster catch uses a wide carrier-deck-style observation shot
   (tower + chopsticks + descending booster all in frame, no zoom close-up)"""

import shutil, sys, io

FILE = "starship_mars.html"

EDITS = [
    # 1. global framing margin: 1.15 -> 1.35 (whole vehicle always in frame)
    ("  return 0.5*frameH*(margin||1.15)/Math.tan(Math.min(vFov,hFov)*0.5);",
     "  return 0.5*frameH*(margin||1.35)/Math.tan(Math.min(vFov,hFov)*0.5);"),

    # 2. catch main cam: wide observation shot instead of zoomed close-up
    ("""    /* ---- CATCH CLOSE-UP: the main camera progressively zooms from the full
       booster down into the Mechazilla chopstick cradle as the soft-catch
       approach completes, so the grab is clearly visible. ---------------- */
    var zc=s01((curTB-0.55)/0.35);
    tmpTgt1.copy(boostWorld); tmpTgt1.y+=32;
    tmpTgt1.lerp(catchV,zc*0.85);
    fh=lerp(104,60,zc);""",
     """    /* ---- WIDE OBSERVATION SHOT (carrier-deck style): frame the whole
       Mechazilla tower, chopstick arms AND the descending booster together
       so the catch is watched from a distance — like watching jets trap on
       a carrier — instead of a zoomed close-up of the grab. -------------- */
    tmpTgt1.copy(boostWorld);
    tmpTgt1.lerp(catchV,0.45);
    tmpTgt1.y=lerp(boostWorld.y+20,catchV.y+40,0.5);
    fh=300;"""),

    # 3. phase-1 PIP: ship gets full frame + margin (whole rocket visible)
    ("    updateCamGeneric(pipCam,lookPip,tmpTgt2,0,pipAngle,dt,false,f.ch);",
     "    updateCamGeneric(pipCam,lookPip,tmpTgt2,0,pipAngle,dt,false,f.ch*1.25);"),

    # 4. phase-2 PIP: was cropped to 40% — show the full ship instead
    ("    updateCamGeneric(pipCam,lookPip,tmpTgt2,0,pipAngle,dt,false,f.ch*0.4);",
     "    updateCamGeneric(pipCam,lookPip,tmpTgt2,0,pipAngle,dt,false,f.ch*1.15);"),
]

def main():
    with io.open(FILE, "r", encoding="utf-8") as f:
        src = f.read()

    ok = True
    for i, (old, new) in enumerate(EDITS, 1):
        n = src.count(old)
        if n != 1:
            print(f"[EDIT {i}] FAIL — anchor found {n}x: {old.splitlines()[0][:60]!r}")
            ok = False
        elif new in src:
            print(f"[EDIT {i}] SKIP — already applied")
        else:
            src = src.replace(old, new, 1)
            print(f"[EDIT {i}] OK")

    if not ok:
        print("\nABORTED — no changes written.")
        sys.exit(1)

    shutil.copy2(FILE, FILE + ".bak4")
    with io.open(FILE, "w", encoding="utf-8") as f:
        f.write(src)
    print(f"\nSplit-view fixes applied. Backup: {FILE}.bak4")

if __name__ == "__main__":
    main()
