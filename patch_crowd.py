# -*- coding: utf-8 -*-
import io, sys

F = 'starship_mars.html'
src = io.open(F, encoding='utf-8').read()
n = 0

def rep(old, new, tag):
    global src, n
    if old not in src:
        sys.exit('PATCH FAILED at %s — snippet not found (file may have changed).' % tag)
    src = src.replace(old, new, 1)
    n += 1
    print('ok:', tag)

# 1) CROWD NO LONGER KILLS THE PIP ------------------------------------------
rep("""function pipOn(){
  if(crowdLock)return false;   // crowd view is LOCKED — no split-view hijack
  return splitActive()&&(phase!==1||boosterGroup.visible);
}""",
"""function pipOn(){
  /* CROWD FIX: the grandstand cam NO LONGER disables split view. In phase 1
     the MAIN view is the locked crowd watching the BOOSTER RETURN while the
     inset PiP tracks STARSHIP climbing toward Mars — the intended split.  */
  return splitActive()&&(phase!==1||boosterGroup.visible);
}""", 'pipOn allows split in crowd view')

# 2) IN PHASE 1, CROWD CAM RIDES THE MAIN VIEW ON THE BOOSTER ---------------
rep("""  var mainMode=camMode;
  if(split&&phase===1){
    boosterGroup.getWorldPosition(boostWorld);
    mainMode=0;""",
"""  var mainMode=camMode;
  if(split&&phase===1){
    boosterGroup.getWorldPosition(boostWorld);
    /* CROWD FIX: from the grandstand the MAIN view watches the booster's
       boostback return into the Mechazilla arms; the PiP keeps Starship. */
    mainMode=crowdLock?4:0;""", 'phase-1 main cam = crowd when crowd locked')

# 3) CROWD RUMBLE + AUDIO DELAY TRACK THE BOOSTER, NOT THE SHIP -------------
rep("""    var cdist=camera.position.distanceTo(rocketGroup.position);
    var thrNow=Math.max(throttle,(phase===1?boostRelight:0));
    crowdThr=delayedThrust(cdist,csp);""",
"""    /* CROWD FIX: during boostback the acoustic delay & rumble track the
       RETURNING BOOSTER — the roar arrives from where the flame actually is. */
    var cSrc=(crowdLock&&phase===1&&!boostAttached)?boosterGroup.position:rocketGroup.position;
    var cdist=camera.position.distanceTo(cSrc);
    crowdThr=delayedThrust(cdist,csp);""", 'crowd rumble distance tracks booster')

rep("""      engThr=delayedThrust(camera.position.distanceTo(rocketGroup.position),csp2);""",
"""      var engSrc=(phase===1&&!boostAttached)?boosterGroup.position:rocketGroup.position;
      engThr=delayedThrust(camera.position.distanceTo(engSrc),csp2);""", 'engine audio delay tracks booster')

# 4) CROWD CAM FALLS BACK SAFELY IN DEEP SPACE (transit) --------------------
rep("""  }else if(mode===4){ /* CROWD grandstand — locked live viewpoint with subtle
                         handheld sway; works on Earth AND Mars terrain ----- */
    var kz=1/camZoom;""",
"""  }else if(mode===4){ /* CROWD grandstand — locked live viewpoint with subtle
                         handheld sway; works on Earth AND Mars terrain.
                         In deep space (transit) fall back to chase cam ------ */
    if(worldCtx()==='transit'){
      var d0=fitDist(cam,frameH)/camZoom;
      out.set(tgt.x, tgt.y+d0*0.30, tgt.z+d0*1.05);
      return;
    }
    var kz=1/camZoom;""", 'crowd cam transit fallback')

# 5) SPLIT TOGGLE NO LONGER BLOCKED IN CROWD VIEW ----------------------------
rep("""function toggleSplit(){
  if(crowdLock)return;   // crowd view stays locked — split disabled
  splitOverride=!splitActive();""",
"""function toggleSplit(){
  splitOverride=!splitActive();""", 'toggleSplit unblocked for crowd')

# 6) clearer crowd cam + split labels ----------------------------------------
rep("""  if(m===4)flashEvent('🎇 CROWD VIEW ▸ LIVE FROM THE GRANDSTAND');""",
"""  if(m===4)flashEvent('🎇 CROWD VIEW ▸ GRANDSTAND · WATCHING BOOSTER RETURN (INSET: STARSHIP)');""",
 'crowd flash text')

rep("""  }else{
    pipLabel.textContent='STARSHIP ▸ CLIMB';
    viewTag.textContent='MAIN: BOOSTBACK ▸ MECHAZILLA SOFT-CATCH   ·   INSET: STARSHIP CONTINUING TO MARS';
  }""",
"""  }else{
    pipLabel.textContent='STARSHIP ▸ CLIMB TO MARS';
    viewTag.textContent=(crowdLock?'MAIN: 🎇 CROWD GRANDSTAND ▸ BOOSTER RETURN':'MAIN: BOOSTBACK ▸ MECHAZILLA SOFT-CATCH')+'   ·   INSET: STARSHIP CONTINUING TO MARS';
  }""", 'split labels mention booster return')

io.open(F, 'w', encoding='utf-8').write(src)
print('\nDONE — %d patches applied to %s' % (n, F))
