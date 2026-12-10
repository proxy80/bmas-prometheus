#!/usr/bin/env python3
"""patch_bellyglow.py — realistic Mars entry heating on the Starship belly:
1. Emissive heat-shield shell on the windward side, driven by aero heating:
   incandescent white-orange at peak → orange-red → deep red as it cools
2. Turbulent flicker (boundary-layer simulation) on glow + entry light
3. Glowing embers stream AFT off the belly — hot particles cooling along
   the trail, showing kinetic energy bleeding into the air
4. Glow fades out smoothly as the ship descends and heat decays"""

import shutil, sys, io

FILE = "starship_mars.html"

EDITS = [

# ---- 1. state variables ------------------------------------------------------
("""var plasmaAcc=0, sparkAcc=0, dustAcc=0, padAcc=0, trailAcc=0;""",
 """var plasmaAcc=0, sparkAcc=0, dustAcc=0, padAcc=0, trailAcc=0;
var bellyGlowMat=null, entryEmberAcc=0;"""),

# ---- 2. emissive heat-shield shell on the windward belly ----------------------
("""  shield.position.y=24; shipGroup.add(shield);""",
 """  shield.position.y=24; shipGroup.add(shield);
  /* ---- RE-ENTRY HEAT GLOW — emissive shell over the belly heat shield.
     Kinetic energy of the vehicle bleeds into the atmosphere as frictional
     heating; opacity + color are driven each frame by the aero heat value. -- */
  var bellyGlow=new THREE.Mesh(new THREE.CylinderGeometry(4.72,4.72,47,24,1,true,Math.PI*0.58,Math.PI*0.84),
    new THREE.MeshBasicMaterial({color:0xff3808,transparent:true,opacity:0,
      blending:THREE.AdditiveBlending,depthWrite:false,side:THREE.DoubleSide,fog:false}));
  bellyGlow.position.y=24; shipGroup.add(bellyGlow);
  bellyGlowMat=bellyGlow.material;"""),

# ---- 3. glow drive + ember stream at the top of the entry block ---------------
("""  if(inEntry){
    plasmaAcc+=heat*900*dt;                        // denser entry plasma""",
 """  if(inEntry){
    /* ---- belly heat glow: incandescent → orange → deep red as kinetic
       heating decays with descent; flicker = turbulent boundary layer ------- */
    var gh=clamp(heat*1.15,0,1);
    var flick=0.82+0.18*Math.sin(clockT*47)*Math.random();
    bellyGlowMat.opacity=gh*flick*0.9;
    if(heat>0.66){
      bellyGlowMat.color.setRGB(1,0.55+(heat-0.66)*0.9,0.18);          // white-hot orange
    }else if(heat>0.3){
      bellyGlowMat.color.setRGB(0.6+heat*0.6,0.16+heat*0.55,0.03);     // orange-red
    }else{
      bellyGlowMat.color.setRGB(0.45+heat*0.5,0.06+heat*0.3,0.02);     // deep cooling red
    }
    /* ---- embers: glowing gas streaming AFT off the belly, each particle
       cooling from white → red along its trail as the air slows it --------- */
    entryEmberAcc+=heat*260*dt;
    while(entryEmberAcc>=1){
      entryEmberAcc--;
      var ea=Math.PI*1.5+(Math.random()-0.5)*2.6, ey=Math.random()*56;
      shipPtWorld(_wv,Math.cos(ea)*5.1,ey,Math.sin(ea)*5.1);
      var hot=Math.random()*heat;
      spawnP(plasmaPool,_wv.x,_wv.y,_wv.z,
        -UP.x*(170+heat*220)+(Math.random()-0.5)*50,
        -UP.y*(170+heat*220)+(Math.random()-0.5)*50,
        -UP.z*(170+heat*220)+(Math.random()-0.5)*50,
        0.45+Math.random()*0.7,
        0.7+hot*0.3, 0.12+hot*0.75, 0.03+hot*0.25);
    }
    plasmaAcc+=heat*900*dt;                        // denser entry plasma"""),

# ---- 4. entry light flickers with the boundary layer ----------------------------
("""    entryLight.intensity=heat*7;""",
 """    entryLight.intensity=heat*7*flick;"""),

# ---- 5. glow cools out smoothly once heating stops -------------------------------
("""  }else{ bowShock.visible=false; entryLight.intensity=0; }""",
 """  }else{ bowShock.visible=false; entryLight.intensity=0;
    if(bellyGlowMat&&bellyGlowMat.opacity>0)
      bellyGlowMat.opacity=Math.max(0,bellyGlowMat.opacity-dt*2);   // cool-off fade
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

    shutil.copy2(FILE, FILE + ".bak7")
    with io.open(FILE, "w", encoding="utf-8") as f:
        f.write(src)
    print(f"\nBelly heat glow applied. Backup: {FILE}.bak7")

if __name__ == "__main__":
    main()
