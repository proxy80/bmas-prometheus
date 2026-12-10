#!/usr/bin/env python3
"""patch_postflight.py — four upgrades:
1. FIX: commentator loop — telemetry callouts stop once landed
2. Post-flight mission summary + crowd cheers + sponsor credit
   ("Bare Metal Applied Science") after Mars touchdown
3. Mission recycle: cycle restarts from launch after the report
4. 1-in-5 random weather delay at launch: hold, jump 3-5 days,
   resume countdown after 4 seconds"""

import shutil, sys, io

FILE = "starship_mars.html"

EDITS = [

# ---- 1. stop telemetry callout loop after touchdown -------------------------
("""  if(!CD.active&&phase>=1&&phase<=5&&clockT-VOX.teleT>11){""",
 """  if(!CD.active&&!landed&&phase>=1&&phase<=5&&clockT-VOX.teleT>11){"""),

# ---- 2. post-flight state variables ------------------------------------------
("""var hudAcc=0, pillAcc=0, pillFrames=0, ringTimer=0, crackleRnd=0;""",
 """var hudAcc=0, pillAcc=0, pillFrames=0, ringTimer=0, crackleRnd=0;
var postT=-1, POSTFrep1=false, POSTFrep2=false;"""),

# ---- 3. reset post-flight state in setPhase -----------------------------------
("""  brakeFx=false; steepFx=false; boomAuto=false;""",
 """  brakeFx=false; steepFx=false; boomAuto=false;
  postT=-1; POSTFrep1=false; POSTFrep2=false;"""),

# ---- 4. 1-in-5 launch weather delay -------------------------------------------
("""    flapTarget=0; flapAngle=0; legDeploy=0;
    startCountdown();""",
 """    flapTarget=0; flapAngle=0; legDeploy=0;
    startCountdown();
    /* ---- 1-in-5 RANGE WEATHER DELAY: hold the attempt, jump 3-5 days
       forward, recycle the countdown after a 4-second hold. ------------------ */
    if(Math.random()<0.2){
      CD.active=false;
      SCRUB.hold=true; SCRUB.t=0;
      SCRUB.day+=3+Math.floor(Math.random()*3);
      showScrubNotice(SCRUB.day,true);
      flashEvent('\\u26c8 LAUNCH DELAY \\u25b8 WEATHER HOLD \\u00b7 T+'+SCRUB.day+' DAYS');
    }"""),

# ---- 5. weather hold resumes after 4 seconds (was 7) ----------------------------
("""    if(SCRUB.t>7){""",
 """    if(SCRUB.t>4){"""),

# ---- 6. arm the post-flight report at touchdown -----------------------------------
("""      voxSay('Touchdown! We have landing confirmation on Mars.',1);""",
 """      voxSay('Touchdown! We have landing confirmation on Mars.',1);
      postT=0;"""),

# ---- 7. post-flight report + mission recycle in the main loop -----------------------
("""    computeFlight(dt);""",
 """    computeFlight(dt);
    /* ---- POST-FLIGHT REPORT + MISSION RECYCLE -------------------------------
       After Mars touchdown the commentator delivers the mission summary while
       the crowd cheers, credits the sponsor — Bare Metal Applied Science —
       then the whole mission recycles back to launch and the cycle starts over. */
    if(postT>=0&&phase===5&&landed){
      postT+=dt;
      if(!POSTFrep1&&postT>3.5){
        POSTFrep1=true; auCheer(0.55,9);
        voxSay('Mission summary. Booster soft caught at Starbase. Ship crossed interplanetary space, survived Mars entry, belly flop descent, flip and landing burn — and touched down clean on Mars. What a flight!',1);
      }
      if(!POSTFrep2&&postT>12){
        POSTFrep2=true; auCheer(0.65,10);
        voxSay('This live broadcast from Mars is sponsored by Bare Metal Applied Science. Thank you for watching — see you at the next launch!',1);
      }
      if(postT>21){
        postT=-1;
        setPhase(0);
        flashEvent('\\ud83d\\ude80 NEW MISSION \\u25b8 RECYCLING TO LAUNCH');
      }
    }"""),
]

def main():
    with io.open(FILE, "r", encoding="utf-8") as f:
        src = f.read()

    ok = True
    for i, (old, new) in enumerate(EDITS, 1):
        n = src.count(old)
        if n != 1:
            print(f"[EDIT {i}] FAIL — anchor found {n}x: {old.splitlines()[0][:64]!r}")
            ok = False
        elif new in src:
            print(f"[EDIT {i}] SKIP — already applied")
        else:
            src = src.replace(old, new, 1)
            print(f"[EDIT {i}] OK")

    if not ok:
        print("\nABORTED — no changes written.")
        sys.exit(1)

    shutil.copy2(FILE, FILE + ".bak6")
    with io.open(FILE, "w", encoding="utf-8") as f:
        f.write(src)
    print(f"\nPost-flight + recycle + weather delay applied. Backup: {FILE}.bak6")

if __name__ == "__main__":
    main()
