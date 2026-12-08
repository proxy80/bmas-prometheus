#!/usr/bin/env python3
"""patch_starship.py — surgical edits to starship_mars.html
Adds: crush-core landing legs, touchdown velocity HUD, regolith settle animation.
Safe: backs up first, verifies every anchor exists exactly once before writing."""

import shutil, sys, io

FILE = "starship_mars.html"

EDITS = [
    # 1. new state variables
    ("""var boomAuto=false;
var camZoom=1;""",
     """var boomAuto=false;
var camZoom=1;
var tdVel=0, settleT=0;"""),

    # 2. leg container declaration
    ("var flapPivots=[], legPivots=[];",
     "var flapPivots=[], legPivots=[], legRoots=[];"),

    # 3. build the six legs with crush-core pistons after the flap IIFE
    ("""  flap(12.0, 0,          10.0,4.6, -1);
  flap(12.0, Math.PI,    10.0,4.6, -1);
})();""",
     """  flap(12.0, 0,          10.0,4.6, -1);
  flap(12.0, Math.PI,    10.0,4.6, -1);
})();
(function(){ // SIX LANDING LEGS with gold crush-core pistons + footpads
  var padMat=new THREE.MeshStandardMaterial({color:0x555c66,metalness:0.6,roughness:0.5});
  var coreMat=new THREE.MeshStandardMaterial({color:0xd8b040,metalness:0.4,roughness:0.5});
  for(var i=0;i<6;i++){
    var a=i/6*Math.PI*2+Math.PI/6;
    var root=new THREE.Group();
    root.position.set(Math.cos(a)*4.2,8,Math.sin(a)*4.2);
    root.rotation.y=Math.PI/2-a;
    var piv=new THREE.Group(); root.add(piv);
    var up=new THREE.Mesh(new THREE.BoxGeometry(0.9,13,1.1),padMat);
    up.position.set(0,-6.5,0); piv.add(up);
    var core=new THREE.Mesh(new THREE.CylinderGeometry(0.5,0.5,6,10),coreMat);
    core.position.set(0,-16,0); piv.add(core);
    var pad=new THREE.Mesh(new THREE.CylinderGeometry(1.7,1.9,0.5,12),padMat);
    pad.position.set(0,-19.2,0); piv.add(pad);
    shipGroup.add(root);
    legRoots.push({piv:piv,core:core,pad:pad});
  }
})();"""),

    # 4. reset new state in setPhase
    ("  brakeFx=false; steepFx=false; boomAuto=false;",
     """  brakeFx=false; steepFx=false; boomAuto=false;
  tdVel=0; settleT=0;"""),

    # 5. deploy legs during flip
    ("""    var t=tN;
    var flipK=s01(t/0.22);
    legDeploy=flipK;""",
     """    var t=tN;
    var flipK=s01(t/0.22);
    legDeploy=flipK;
    for(var li=0;li<legRoots.length;li++)legRoots[li].piv.rotation.z=lerp(0.05,1.32,flipK);"""),

    # 6a. record touchdown velocity + settle timer
    ("""    if(!landed&&alt5<=deck+0.8){
      landed=true;
      rocketGroup.position.y=deck;""",
     """    if(!landed&&alt5<=deck+0.8){
      landed=true;
      settleT=0; tdVel=hudVel;
      rocketGroup.position.y=deck;"""),

    # 6b. touchdown flash with velocity verdict
    ("        flashEvent('TOUCHDOWN \u2713');",
     "        flashEvent('TOUCHDOWN \u2713 \u00b7 TD VEL '+tdVel.toFixed(1)+' m/s '+(tdVel<3?'NOMINAL':'\u26a0 TIP-OVER RISK'));"),

    # 6c. crush-core settle animation before phase clamp
    ("    if(phaseT>=P.dur)phaseT=P.dur;",
     """    /* ---- crush-core settle: vehicle sinks 0.35u as the gold pistons
       compress into the soft Martian regolith ---------------------------- */
    if(landed){
      settleT=Math.min(1,settleT+dt*1.6);
      rocketGroup.position.y=deckY(0,0)-0.35*s01(settleT);
      var crs=1-0.45*s01(settleT);
      for(var lc=0;lc<legRoots.length;lc++)legRoots[lc].core.scale.y=crs;
    }
    if(phaseT>=P.dur)phaseT=P.dur;"""),

    # 7. HUD shows touchdown velocity after landing
    ("  elVel2.textContent=Math.round(hudVel*3.6).toLocaleString('en-US')+' km/h';",
     """  elVel2.textContent=Math.round(hudVel*3.6).toLocaleString('en-US')+' km/h';
  if(landed&&phase===5)elVel2.textContent='TD '+tdVel.toFixed(1)+' m/s';"""),
]

def main():
    with io.open(FILE, "r", encoding="utf-8") as f:
        src = f.read()

    ok = True
    for i, (old, new) in enumerate(EDITS, 1):
        n = src.count(old)
        if n != 1:
            print(f"[EDIT {i}] FAIL — anchor found {n}x (need exactly 1): {old.splitlines()[0][:60]!r}")
            ok = False
        elif new in src and old not in src:
            print(f"[EDIT {i}] SKIP — already applied")
        else:
            src = src.replace(old, new, 1)
            print(f"[EDIT {i}] OK")

    if not ok:
        print("\nABORTED — no changes written. Fix anchors and re-run.")
        sys.exit(1)

    shutil.copy2(FILE, FILE + ".bak")
    with io.open(FILE, "w", encoding="utf-8") as f:
        f.write(src)
    print(f"\nAll edits applied. Backup saved to {FILE}.bak")
    print("Sanity check: awk '/<script>/{f=1;next}/<\\/script>/{f=0}f' " + FILE + " > /tmp/sim.js && node --check /tmp/sim.js")

if __name__ == "__main__":
    main()
