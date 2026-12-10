#!/usr/bin/env python3
"""patch_commentary.py — three upgrades:
1. Zero camera shake during trans-Mars coast (steady space view)
2. Female flight-commentator voice: phase callouts, MECO approach, entry,
   aero-brake, belly-flop, flip, landing + periodic telemetry readouts
   (velocity / altitude / heat) with queue control (min gap + priority cancel)
3. Procedural crowd cheer ambience — Web Audio distant/mic-filtered noise
   bed + clap bursts at liftoff, stage sep, booster catch, touchdown"""

import shutil, sys, io

FILE = "starship_mars.html"

EDITS = [

# ---- 1. zero space shake during coast --------------------------------------
("""  else if(phase===2){ /* ---------- TRANS-MARS COAST ---------- */
""",
"""  else if(phase===2){ /* ---------- TRANS-MARS COAST ---------- */
    shake=0; /* zero-space-shake: steady camera in vacuum, no artificial rumble */
"""),

# ---- 2a. VOX commentator system (after the CD voice setup) -----------------
("""if(window.speechSynthesis){
  CD.voice=pickVoice();
  try{ speechSynthesis.onvoiceschanged=function(){CD.voice=pickVoice();}; }catch(e){}
}""",
"""if(window.speechSynthesis){
  CD.voice=pickVoice();
  try{ speechSynthesis.onvoiceschanged=function(){CD.voice=pickVoice();}; }catch(e){}
}

/* ---- MISSION VOICE — female flight commentator. Graceful fallback when
   speechSynthesis is unavailable. Queue control: minimum gap between routine
   callouts; HIGH-PRIORITY callouts cancel anything queued so the speech
   stack never floods or overlaps. ------------------------------------------ */
var VOX={last:-99,minGap:2.5,priorityGap:0.35,teleT:-99,mecoCall:false};
var VoxPhase=['','Stage separation. The booster heads home to Starbase.',
 'Trans-Mars coast. Engines off, falling toward Mars.',
 'Mars entry. Preparing for aerobraking.',
 'Belly flop descent. Heat shield to the wind.',
 'Flip and landing burn.'];
function voxSay(text,priority){
  try{
    if(!window.speechSynthesis)return;
    var gap=priority?VOX.priorityGap:VOX.minGap;
    if(clockT-VOX.last<gap)return;
    if(priority&&window.speechSynthesis.speaking)speechSynthesis.cancel();
    var u=new SpeechSynthesisUtterance(text);
    if(CD.voice)u.voice=CD.voice;
    u.rate=priority?1.04:0.97; u.pitch=1.15; u.volume=1;
    u.lang=(CD.voice&&CD.voice.lang)||'en-US';
    VOX.last=clockT;
    speechSynthesis.speak(u);
  }catch(e){}
}"""),

# ---- 2b. setPhase: reset flags + phase callout ------------------------------
("""  brakeFx=false; steepFx=false; boomAuto=false;""",
"""  brakeFx=false; steepFx=false; boomAuto=false;
  VOX.mecoCall=false;
  if(i>0)voxSay(VoxPhase[i],1);"""),

# ---- 2c. liftoff voice + cheer ----------------------------------------------
("""      ignFx=true;
      flashEvent('LIFTOFF');""",
"""      ignFx=true;
      flashEvent('LIFTOFF');
      voxSay('Liftoff! Starship has a liftoff from Starbase.',1);
      auCheer(0.5,9);"""),

# ---- 2d. stage sep voice + cheer --------------------------------------------
("""      flashEvent('HOT STAGE SEP \u25b8 '+APPROACH[approachType].name);""",
"""      flashEvent('HOT STAGE SEP \u25b8 '+APPROACH[approachType].name);
      voxSay('Hot stage separation. '+APPROACH[approachType].name.toLowerCase()+'.',1);
      auCheer(0.32,5);"""),

# ---- 2e. approaching-MECO callout -------------------------------------------
("""    var sy=LAUNCH_Y0+500+900*tN+1300*tN*tN;""",
"""    if(!VOX.mecoCall&&tN>0.6){
      VOX.mecoCall=true;
      voxSay('Approaching main engine cutoff. Booster will fall back to the chopsticks.');
    }
    var sy=LAUNCH_Y0+500+900*tN+1300*tN*tN;"""),

# ---- 2f. MECO voice -----------------------------------------------------------
("""      flashEvent('MECO \u2014 MAIN ENGINE CUTOFF \u00b7 T+00:46');""",
"""      flashEvent('MECO \u2014 MAIN ENGINE CUTOFF \u00b7 T+00:46');
      voxSay('Main engine cutoff. Starship continues to Mars.',1);"""),

# ---- 2g. catch voice + cheer ---------------------------------------------------
("""      flashEvent('BOOSTER SOFT-CATCH \u2713 \u00b7 ENGINES CUT');""",
"""      flashEvent('BOOSTER SOFT-CATCH \u2713 \u00b7 ENGINES CUT');
      voxSay('Soft catch confirmed. Booster is safe on the chopsticks. Engines cut.',1);
      auCheer(0.55,8);"""),

# ---- 2h. TMI voice -------------------------------------------------------------
("""flashEvent('TRANS-MARS INJECTION \u2713'); }""",
"""flashEvent('TRANS-MARS INJECTION \u2713'); voxSay('Trans-Mars injection complete. We are on our way to Mars.',1); }"""),

# ---- 2i. entry + steepen voices -------------------------------------------------
("""      flashEvent('MARS ENTRY \u25b8 45\u00b0 BELLY-FIRST AEROBRAKE');""",
"""      flashEvent('MARS ENTRY \u25b8 45\u00b0 BELLY-FIRST AEROBRAKE');
      voxSay('Mars entry interface. Belly first, aerobraking at forty-five degrees.',1);"""),

("""    if(!steepFx&&phaseT>5){ steepFx=true; flashEvent('AEROBRAKE COMPLETE \u25b8 STEEPENING FOR DESCENT'); }""",
"""    if(!steepFx&&phaseT>5){ steepFx=true; flashEvent('AEROBRAKE COMPLETE \u25b8 STEEPENING FOR DESCENT');
      voxSay('Aerobraking complete. Pitching over for descent.',1); }"""),

# ---- 2j. touchdown voice + crowd cheer -------------------------------------------
("""      auThump(); shake=4.5;""",
"""      auThump(); shake=4.5; auCheer(0.6,9);
      voxSay('Touchdown! We have landing confirmation on Mars.',1);"""),

# ---- 2k. periodic telemetry callouts in the HUD update -----------------------------
("""  var mm=Math.floor(met/60),ss=Math.floor(met%60);
  elMet.textContent='T+'+(mm<10?'0':'')+mm+':'+(ss<10?'0':'')+ss;""",
"""  var mm=Math.floor(met/60),ss=Math.floor(met%60);
  elMet.textContent='T+'+(mm<10?'0':'')+mm+':'+(ss<10?'0':'')+ss;
  /* ---- VOX telemetry callouts — periodic velocity / altitude / heat ------------ */
  if(!CD.active&&phase>=1&&phase<=5&&clockT-VOX.teleT>11){
    VOX.teleT=clockT;
    var vs=Math.round(hudVel).toLocaleString('en-US');
    var va=Math.round(hudAlt).toLocaleString('en-US');
    var vtxt='';
    if(phase===1)vtxt='Booster velocity '+vs+' meters per second on the return approach.';
    else if(phase===2)vtxt='Coasting. Closing on Mars at '+vs+' meters per second.';
    else if(phase===3)vtxt='Entry telemetry. Velocity '+vs+' meters per second. Heat shield at '+Math.round(heat*100)+' percent.';
    else if(phase===4)vtxt='Belly flop. Altitude '+va+' meters. Velocity '+vs+' meters per second.';
    else if(phase===5)vtxt='Landing burn. Altitude '+va+' meters. Velocity '+vs+' meters per second.';
    if(vtxt)voxSay(vtxt,0);
  }"""),

# ---- 3a. crowd ambience chain inside auInit -----------------------------------------
("""  AU.sub.connect(sf); sf.connect(AU.subG); AU.subG.connect(AU.master); AU.sub.start();""",
"""  AU.sub.connect(sf); sf.connect(AU.subG); AU.subG.connect(AU.master); AU.sub.start();
  /* ---- CROWD AMBIENCE CHAIN — looping noise through band-pass + low-pass
     = distant, mic-captured spectator roar blended under the engines. ---------- */
  var csrc=ctx.createBufferSource(); csrc.buffer=buf; csrc.loop=true;
  var cbp=ctx.createBiquadFilter(); cbp.type='bandpass'; cbp.frequency.value=1400; cbp.Q.value=0.7;
  var clp=ctx.createBiquadFilter(); clp.type='lowpass'; clp.frequency.value=3000;
  AU.crowdG=ctx.createGain(); AU.crowdG.gain.value=0;
  csrc.connect(cbp); cbp.connect(clp); clp.connect(AU.crowdG); AU.crowdG.connect(AU.master); csrc.start();"""),

# ---- 3b. auCheer — crowd swell + clap bursts ------------------------------------------
("""function toggleAudio(){""",
"""/* ---- CROWD CHEER — swells the distant crowd bed and sprinkles clap bursts
   (filtered high-pass pops) for that grandstand-microphone feel. ---------------- */
function auCheer(peak,dur){
  if(!AU.on||!AU.ctx||!AU.crowdG)return;
  var t=AU.ctx.currentTime;
  AU.crowdG.gain.cancelScheduledValues(t);
  AU.crowdG.gain.setValueAtTime(AU.crowdG.gain.value,t);
  AU.crowdG.gain.linearRampToValueAtTime(peak,t+0.6);
  AU.crowdG.gain.setTargetAtTime(0,t+dur*0.55,dur*0.3);
  for(var c=0;c<6;c++){
    (function(c){ setTimeout(function(){
      if(AU.on)auBurst(2200+Math.random()*1400,0.05,peak*0.3,'highpass');
    },350+c*190+Math.random()*130); })(c);
  }
}
function toggleAudio(){"""),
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

    shutil.copy2(FILE, FILE + ".bak5")
    with io.open(FILE, "w", encoding="utf-8") as f:
        f.write(src)
    print(f"\nCommentary + crowd ambience applied. Backup: {FILE}.bak5")

if __name__ == "__main__":
    main()
