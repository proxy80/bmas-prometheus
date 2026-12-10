#!/usr/bin/env python3
"""patch_starship_legs.py — convert 6-leg rig to 4-leg EAGLE TRANSPORT stance.
Wide X-stance splayed legs (2001/Eagle style): stability comes from a WIDE
footprint polygon under the CoG, not from leg count. 4 points, wide pads."""

import shutil, sys, io

FILE = "starship_mars.html"

# Anchor = the 6-leg IIFE inserted by patch_starship.py
OLD_LEGS = """(function(){ // SIX LANDING LEGS with gold crush-core pistons + footpads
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
})();"""

NEW_LEGS = """(function(){ // FOUR-LEG EAGLE-TRANSPORT STANCE — wide X-splay like the
  // 2001 shuttle: stability = wide footprint polygon under the CoG.
  // Struts angle out hard, pads land far from the hull, cross-braced.
  var padMat=new THREE.MeshStandardMaterial({color:0x555c66,metalness:0.6,roughness:0.5});
  var coreMat=new THREE.MeshStandardMaterial({color:0xd8b040,metalness:0.4,roughness:0.5});
  var brMat=new THREE.MeshStandardMaterial({color:0x3a4048,metalness:0.5,roughness:0.6});
  for(var i=0;i<4;i++){
    var a=i/4*Math.PI*2+Math.PI/4;            // X-configuration (45/135/225/315)
    var root=new THREE.Group();
    root.position.set(Math.cos(a)*4.4,10,Math.sin(a)*4.4);
    root.rotation.y=Math.PI/2-a;
    var piv=new THREE.Group(); root.add(piv);
    var up=new THREE.Mesh(new THREE.BoxGeometry(1.0,12,1.2),padMat);
    up.position.set(0,-6,0); piv.add(up);
    var core=new THREE.Mesh(new THREE.CylinderGeometry(0.55,0.55,6,10),coreMat);
    core.position.set(0,-14.5,0); piv.add(core);
    var pad=new THREE.Mesh(new THREE.CylinderGeometry(2.3,2.6,0.6,14),padMat);
    pad.position.set(0,-17.8,0); piv.add(pad);
    // cross-brace strut back to the hull (Eagle-transport look)
    var br=new THREE.Mesh(new THREE.BoxGeometry(0.5,9,0.5),brMat);
    br.position.set(0,-5.5,0); br.rotation.x=0.5; br.position.z=2.2; piv.add(br);
    shipGroup.add(root);
    legRoots.push({piv:piv,core:core,pad:pad});
  }
})();"""

EDITS = [
    (OLD_LEGS, NEW_LEGS),

    # wider splay on deploy (1.32 -> 1.52 rad ≈ 87° — near-horizontal, max footprint)
    ("for(var li=0;li<legRoots.length;li++)legRoots[li].piv.rotation.z=lerp(0.05,1.32,flipK);",
     "for(var li=0;li<legRoots.length;li++)legRoots[li].piv.rotation.z=lerp(0.05,1.52,flipK);"),

    # touchdown verdict now cites the 4-point stance
    ("        flashEvent('TOUCHDOWN \u2713 \u00b7 TD VEL '+tdVel.toFixed(1)+' m/s '+(tdVel<3?'NOMINAL':'\u26a0 TIP-OVER RISK'));",
     "        flashEvent('TOUCHDOWN \u2713 \u00b7 4-PT STANCE \u00b7 TD VEL '+tdVel.toFixed(1)+' m/s '+(tdVel<3?'NOMINAL':'\u26a0 TIP-OVER RISK'));"),

    # HUD stance readout
    ("  if(landed&&phase===5)elVel2.textContent='TD '+tdVel.toFixed(1)+' m/s';",
     "  if(landed&&phase===5)elVel2.textContent='TD '+tdVel.toFixed(1)+' m/s \u00b7 4-PT \u2713';"),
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

    shutil.copy2(FILE, FILE + ".bak2")
    with io.open(FILE, "w", encoding="utf-8") as f:
        f.write(src)
    print(f"\nEagle stance applied. Backup: {FILE}.bak2")

if __name__ == "__main__":
    main()
