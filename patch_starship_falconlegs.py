#!/usr/bin/env python3
"""patch_starship_falconlegs.py — Falcon 9-style legs: stow folded UP against
the hull, deploy DOWN to near-vertical (slight outward toe). Pads sized so
footpads contact ground as bells clear it."""

import shutil, sys, io

FILE = "starship_mars.html"

OLD_LEGS = """(function(){ // FOUR-LEG EAGLE-TRANSPORT STANCE — wide X-splay like the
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

NEW_LEGS = """(function(){ // FALCON-9-STYLE LANDING LEGS — stow folded UP against the
  // hull, swing DOWN to near-vertical on landing (slight outward toe).
  // Leg drop sized so footpads contact ground as the engine bells clear it.
  var padMat=new THREE.MeshStandardMaterial({color:0x555c66,metalness:0.6,roughness:0.5});
  var coreMat=new THREE.MeshStandardMaterial({color:0xd8b040,metalness:0.4,roughness:0.5});
  var brMat=new THREE.MeshStandardMaterial({color:0x3a4048,metalness:0.5,roughness:0.6});
  for(var i=0;i<4;i++){
    var a=i/4*Math.PI*2+Math.PI/4;            // X-configuration (45/135/225/315)
    var root=new THREE.Group();
    root.position.set(Math.cos(a)*4.4,10,Math.sin(a)*4.4);
    root.rotation.y=Math.PI/2-a;
    var piv=new THREE.Group(); root.add(piv);
    var up=new THREE.Mesh(new THREE.BoxGeometry(1.0,8,1.2),padMat);
    up.position.set(0,-4,0); piv.add(up);
    var core=new THREE.Mesh(new THREE.CylinderGeometry(0.55,0.55,3.5,10),coreMat);
    core.position.set(0,-9.75,0); piv.add(core);
    var pad=new THREE.Mesh(new THREE.CylinderGeometry(2.1,2.4,0.6,14),padMat);
    pad.position.set(0,-11.9,0); piv.add(pad);
    // cross-brace strut back to the hull
    var br=new THREE.Mesh(new THREE.BoxGeometry(0.5,6.5,0.5),brMat);
    br.position.set(0,-4.5,0); br.rotation.x=0.45; br.position.z=1.8; piv.add(br);
    shipGroup.add(root);
    legRoots.push({piv:piv,core:core,pad:pad});
  }
})();"""

EDITS = [
    (OLD_LEGS, NEW_LEGS),

    # Falcon 9 motion: stow folded UP along hull (2.75 rad) -> deploy DOWN
    # to near-vertical with slight outward toe (0.14 rad ≈ 8°)
    ("for(var li=0;li<legRoots.length;li++)legRoots[li].piv.rotation.z=lerp(0.05,1.52,flipK);",
     "for(var li=0;li<legRoots.length;li++)legRoots[li].piv.rotation.z=lerp(2.75,0.14,flipK);"),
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

    shutil.copy2(FILE, FILE + ".bak3")
    with io.open(FILE, "w", encoding="utf-8") as f:
        f.write(src)
    print(f"\nFalcon-9 legs applied. Backup: {FILE}.bak3")

if __name__ == "__main__":
    main()
