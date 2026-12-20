"use strict";
const $=id=>document.getElementById(id);
const say=(id,v)=>{$(id).textContent=v;};
const frame=$("frame"), pen=frame.getContext("2d"), video=$("video");
const raw=document.createElement("canvas");
raw.width=frame.width;raw.height=frame.height;
const ctx=raw.getContext("2d");
const scanId=()=>crypto.randomUUID().replaceAll("-","");
const valid=v=>Number.isInteger(v)&&v>0&&v<=4000;
const mode=new URLSearchParams(location.search).get("mode");
const relayMode=mode==="indoor-relay-local"||mode==="gps-relay-local";
const bleMode=mode==="indoor-ble-local"||mode==="gps-ble-local";
const indoorMode=mode==="indoor-camera"||mode==="indoor-hardware-local"||mode==="indoor-ble-local"||mode==="indoor-relay-local";
const localHardware=mode==="gps-hardware-local"||mode==="indoor-hardware-local"||bleMode||relayMode;
const cameraOnly=mode==="gps-camera"||mode==="indoor-camera";
const privateLocal=cameraOnly||localHardware;
const indoorPlan=new IndoorPlan();
let indoorSelect="start",indoorRemaining=null,indoorPaused=false,indoorRecording=false;
const voiceMode=location.protocol==="https:"||mode==="voice"||mode==="gps"||privateLocal;
const gpsMode=mode==="gps"||mode==="gps-camera"||mode==="gps-hardware-local"||mode==="gps-ble-local"||mode==="gps-relay-local";
const gpsNavigator=new GpsNavigator();
let gpsFix=null,gpsWatch=null,gpsEpoch=0,gpsDestination=null,gpsPlaces=[],gpsPlanning=false,gpsSpokenStep=-1;
const requestedProvider=new URLSearchParams(location.search).get("maps");
let routeProvider=["google","amazon"].includes(requestedProvider)?requestedProvider:"heigit";
const fixtureMode=!voiceMode&&mode==="motor-stand";
const corridorMode=fixtureMode||voiceMode||mode==="corridor"||mode==="path";
const pathMode=!fixtureMode&&mode==="path";
const pathTracker=new PathTracker();
let orientationAt=-Infinity,lastPathPhase="";
let backend="",local=false,access="",offset=0,scan="",run=0;
let usb=null,decoder,media=null,latestFloor=null,frontAt=0,baseline=null,samples=null;
let hasStream=false,lastImage=0,lastFrame=0,analyzing=false,reference=false,photo=null;
let until=0,permissionEpoch=0,photoEpoch=0,usbBusy=false;
let voice=false,lastSpoken=0,lastTurn=0,scanUntil=0;
let autoMode=false,starting=false;
let pose=null,framePose=null,mountPitch=null,turnTarget=null;
let movedAt=0,lastCueAt=0;
let pendingTurn=null,stopSpeaking=false,stopSpokenAt=-Infinity;
let completedTurn=null;
let fixtureArm=null,fixtureBusy=false,fixtureFault=false,fixtureDepth=null,fixtureCandidate=null;
let lastCorridorHazard="",clearCorridorAt=0;
let voiceControl=null,navigating=false,lastVoiceReport="Waiting for synchronized readings.";
const corridorPhrases={
  person_ahead:"Person detected ahead.",
  chair_ahead:"Chair detected ahead.",
  table_ahead:"Table detected ahead.",
  object_ahead:"Camera detected an obstacle ahead.",
  range_ahead:"The depth sensor detects an obstacle ahead.",
  possible_drop:"Possible drop ahead.",
  possible_step:"Possible step ahead.",
  floor_unknown:"Floor distance is unknown.",
  too_close:"Obstacle very close.",
  unlocated_hazard:"Possible obstacle. Its position is unknown.",
  heading_correction:"Correcting the corridor heading.",
  path_recovery:"Returning toward the original path.",
  crossing_requires_confirmation:"Possible road crossing. Stop and assess traffic independently.",
  passing_obstacle:"Return direction blocked. Opening ahead alongside the obstacle.",
  opening_ahead:"Opening detected ahead.",
  depth_unknown:"Depth data is incomplete."
};
const corridorHazards=new Set([
  "person_ahead","chair_ahead","table_ahead","object_ahead","range_ahead",
  "possible_drop","possible_step","floor_unknown","too_close","unlocated_hazard"
]);
const now=()=>Math.round(performance.timeOrigin+performance.now()+offset);
async function post(path,body={}){
  const headers={"Content-Type":"application/json","X-Sarathi":"bench"};
  if(access)headers.Authorization="Bearer "+access;
  const r=await fetch("/api/"+path,{method:"POST",headers,body:JSON.stringify(body),
      signal:AbortSignal.timeout(path==="route"?16000:4200),cache:"no-store"});
  if(!r.ok){
    const detail=path==="route"?await r.json().catch(()=>({})):{};
    throw Error(r.status===401?"Check your bench access token.":detail.error||"Bench unavailable ("+r.status+").");
  }
  return r.json();
}
function hold(reason){
  until=0;
  say("action","Hold");
  say("reason",reason);
  if(corridorMode)say("motorPreview","Motor preview: idle.");
}
function releaseFixture(message="Motor idle."){
  fixtureArm=null;
  fixtureCandidate=null;
  if(fixtureMode){
    say("fixtureEnable","Run one stand pulse");
    if(!fixtureBusy&&!fixtureFault)say("fixtureStatus",message);
  }
}
function armFixture(){
  if(!fixtureMode||fixtureBusy||fixtureFault||fixtureArm||document.hidden)return;
  const waiting=!usb?.live?"Connect the ESP32 over USB."
    :!analyzing?"Camera analysis needs to be running."
    :!pose?"Point the rear camera across the room and check phone orientation."
    :!baseline?"Waiting for a stable flat-floor baseline.":null;
  if(waiting){say("fixtureStatus",waiting+" Motor idle.");return;}
  const ticket={spokenAt:null,until:performance.now()+4500,used:false,waitReason:"No new steering decision."};
  fixtureArm=ticket;
  say("fixtureEnable","Cancel pulse");
  setTimeout(()=>{
    if(fixtureArm===ticket&&!ticket.used)releaseFixture("No pulse sent. "+ticket.waitReason);
  },4500);
  voice="speechSynthesis" in window;
  const started=speak("Stop.",()=>{
    if(fixtureArm!==ticket)return;
    ticket.spokenAt=performance.now();
    say("fixtureStatus","Stop finished. Waiting for a fresh steering decision.");
  },()=>{
    releaseFixture();
    say("fixtureStatus","Stop did not finish. Motor idle.");
  });
  if(started)say("fixtureStatus","Waiting for Stop to finish.");
  else{
    releaseFixture();
    say("fixtureStatus","Speech is unavailable or busy. Try Test voice. Motor idle.");
  }
}
async function applyFixtureDecision(candidate,preview,sent){
  const ticket=fixtureArm, port=usb;
  if(!ticket||ticket.spokenAt===null||sent<ticket.spokenAt||ticket.used||fixtureBusy||fixtureFault||!port?.live)return;
  fixtureCandidate=candidate;
  const yaw=pose?.yaw;
  const allowed=()=>fixtureArm===ticket&&fixtureCandidate===candidate&&usb===port&&port.live&&analyzing&&!document.hidden
    &&now()<candidate.expires_ms&&performance.now()<ticket.until&&pose&&yaw!==undefined
    &&Math.abs(headingDelta(pose.yaw,yaw))<=4
    &&mountPitch!==null&&Math.abs(pose.pitch-mountPitch)<=8
    &&fixtureDepth?.[candidate.turn_deg<0?"left":"right"]===true
    &&photo&&!photo.problem&&now()-photo.at_ms<1200
    &&!(candidate.turn_deg<0?photo.blocked.slice(0,2):photo.blocked.slice(2)).some(Boolean)
    &&latestFloor?.row.timeout===false&&valid(latestFloor.row.raw_mm)&&baseline
    &&Math.abs(latestFloor.row.raw_mm-baseline)<150;
  if(!allowed()){
    ticket.waitReason="The candidate expired or the latest sensor and camera checks did not agree.";
    say("fixtureStatus",ticket.waitReason);
    return;
  }
  ticket.used=true;
  fixtureBusy=true;
  try {
    say("fixtureStatus","Requesting "+preview+" from the ESP32.");
    await port.fixturePulse(preview,allowed);
    say("fixtureStatus","Wheel pulse ended. ESP32 confirmed idle.");
  }catch(error){
    fixtureFault=true;
    say("fixtureStatus",error.message+" Switch the AA pack off.");
  }finally{
    fixtureBusy=false;
    fixtureArm=null;
    fixtureCandidate=null;
    say("fixtureEnable","Run one stand pulse");
  }
}
function speak(text,onEnd,onFailure){
  if(!voice||speechSynthesis.speaking||speechSynthesis.pending)return false;
  const message=new SpeechSynthesisUtterance(text);
  message.lang="en-IN";
  voiceControl?.pauseForSpeech();
  message.onend=()=>{
    voiceControl?.resumeAfterSpeech();
    onEnd?.();
  };
  message.onerror=event=>{
    voiceControl?.resumeAfterSpeech();
    onFailure?.();
    if(autoMode&&event.error==="not-allowed"){
      $("gate").hidden=false;
      say("note","Tap Connect once to allow voice on this page.");
    }
  };
  speechSynthesis.speak(message);
  return true;
}
function showTurn(turn,expires=0,evidence=null,cause=""){
  if(turnTarget)return;
  if(!Number.isInteger(turn)||Math.abs(turn)<5||Math.abs(turn)>15||expires<=now()){
    pendingTurn=null;
    scanUntil=0;
    say("scanCue","Waiting for a side to inspect.");
    return;
  }
  if(!(cameraOnly?(!completedTurn||evidence?.cameraAt>completedTurn.finishedAt):mayCueAfterTurn(completedTurn,turn,evidence))){
    pendingTurn=null;
    scanUntil=0;
    say("scanCue","Hold. Waiting for a changed view.");
    return;
  }
  pendingTurn={degrees:turn,expires,yaw:pose?.yaw,evidence,cause};
  scanUntil=performance.now()+Math.max(0,expires-now());
  speakPendingTurn();
}
function speakPendingTurn(){
  if(!pendingTurn||pendingTurn.expires<=now()||turnTarget||stopSpeaking)return;
  const time=performance.now();
  const {degrees, yaw, evidence, cause}=pendingTurn;
  if(time-movedAt<300||lastSpoken&&time-lastSpoken<950)return;
  if(pose&&(yaw===undefined||Math.abs(headingDelta(pose.yaw,yaw))>4))return;
  if(pose?time-lastCueAt<1800:degrees===lastTurn)return;
  const turnText=Math.abs(degrees)+" degrees "+(degrees<0?"left":"right");
  const cue=corridorPhrases[cause]?corridorPhrases[cause]+" Check "+turnText+".":turnText;
  if(!voice){
    say("scanCue","Stop. "+cue);
    return;
  }
  if(time-stopSpokenAt>2000){
    announceStop("Stop.",cause);
    return;
  }
  if(speak(cue)){
    pendingTurn=null;
    stopSpokenAt=-Infinity;
    lastTurn=degrees;
    lastSpoken=lastCueAt=time;
    say("scanCue",cue);
    if(pose)turnTarget={yaw:pose.yaw,degrees,columns:evidence?.columns||[]};
  }
}
function announceStop(text,cause){
  const epoch=photoEpoch;
  stopSpeaking=speak(text,()=>{
    if(epoch!==photoEpoch)return;
    stopSpeaking=false;
    stopSpokenAt=performance.now();
    setTimeout(speakPendingTurn,0);
  },()=>{
    if(epoch!==photoEpoch)return;
    stopSpeaking=false;
    pendingTurn=null;
    say("scanCue","Hold. Stop announcement did not finish.");
  });
  if(stopSpeaking){
    if(corridorHazards.has(cause))lastCorridorHazard=cause;
    say("scanCue",text);
  }
}
function pathHold(message){
  lastVoiceReport=message;
  pendingTurn=turnTarget=null;
  showTurn(null);
  hold(message);
  if(lastPathPhase!=="hold"&&speak("Stop. "+message))lastPathPhase="hold";
}
function showCorridor(result,evidence,sent){
  const context=result.corridor_context;
  if(indoorMode){
    if(!navigating)return hold("Mark a start and destination, then start the indoor route.");
    const path=result.path,candidate=result.corridor;
    if(path){
      indoorRemaining=path.remaining_m;
      say("indoorStatus",`${path.phase.replaceAll("_"," ")} | ${path.remaining_m.toFixed(2)} m estimated remaining | offset ${path.cross_track_m.toFixed(2)} m`);
      drawIndoorMap();
    }
    if(result.reason==="indoor_arrived"){
      navigating=false;pendingTurn=turnTarget=null;permissionEpoch++;
      hold("Estimated near the marked destination. Verify the actual position.");
      say("indoorStatus","Estimated destination reached. Verify actual position.");
      if(!speak("Stop. Estimated destination reached. Verify your position.")&&voice){speechSynthesis.cancel();setTimeout(()=>speak("Stop. Estimated destination reached. Verify your position."),100);}
      return;
    }
    if(result.reason==="indoor_arrival_confirming"){turnTarget=null;showTurn(null);return hold("Checking estimated arrival.");}
    if(!candidate||candidate.expires_ms<=now()){
      if(result.reason==="corridor_confirming"){turnTarget=null;showTurn(null);return hold("Confirming a fresh camera view.");}
      return pathHold(result.reason.replaceAll("_"," "));
    }
    if(!candidate.turn_deg&&path?.phase!==lastPathPhase){
      const phrase=path.phase==="following"?"Original route direction observed. Inspect the view ahead.":path.phase==="passing_obstacle"?"Return direction blocked. Inspect the view alongside the obstacle.":"Inspect the view toward the original path.";
      if(speak(phrase))lastPathPhase=path.phase;
    }
  }
  if(gpsMode){
    if(!navigating)return hold("Set a GPS walking route first.");
    const path=result.path, candidate=result.corridor;
    const goal=gpsNavigator.goal(Date.now());
    if(!goal)return pathHold("GPS route or location unavailable.");
    if(path?.phase==="detour"&&!gpsNavigator.detour){
      if(!pathTracker.start(goal.reference_yaw,Number($("gpsStride").value),performance.now()))return pathHold("Enter a measured step length before avoiding the obstacle.");
      gpsNavigator.detour=true;permissionEpoch++;
      return pathHold("Obstacle detected. Saving the original route direction.");
    }
    if(gpsNavigator.detour&&path?.source==="local_detour"&&path.phase==="following"&&candidate?.turn_deg===0&&candidate.expires_ms>now()){
      gpsNavigator.detour=false;pathTracker.reset();completedTurn=null;permissionEpoch++;
      say("gpsInstruction","Estimated local path recovered. Rechecking GPS route.");
      return pathHold("Original direction recovered. Checking the route again.");
    }
    if(!candidate||candidate.expires_ms<=now()){
      if(result.reason==="corridor_confirming"){turnTarget=null;showTurn(null);return hold("Confirming fresh obstacle and route data.");}
      return pathHold(result.reason==="crossing_requires_confirmation"?"Possible road crossing. Assess traffic independently.":result.reason.replaceAll("_"," "));
    }
    if(path){
      const progress=Math.round(goal.remaining_m);
      const local=path.source==="local_detour"?` | estimated offset ${path.cross_track_m.toFixed(2)} m`:"";
      say("gpsInstruction",`${goal.instruction} | ${progress} m remaining | ${path.phase}${local}`);
      if(!candidate.turn_deg&&!gpsNavigator.detour&&goal.step_index!==gpsSpokenStep&&goal.step_distance_m<=25&&!crossingText(goal.instruction)){
        const next=`Route maneuver in ${Math.round(goal.step_distance_m)} metres. ${goal.instruction}. Check the surroundings.`;
        if(speak(next))gpsSpokenStep=goal.step_index;
      }else if(!candidate.turn_deg&&lastPathPhase!==path.phase){
        const phrase=path.phase==="passing_obstacle"?"Return direction blocked. Check the opening alongside the obstacle.":path.phase==="following"?"Route direction observed. Check the opening ahead.":"Check the opening toward the route.";
        if(speak(phrase))lastPathPhase=path.phase;
      }
    }
  }
  if(pathMode){
    const path=result.path;
    say("pathStatus",path?`${path.phase} | estimated offset ${path.cross_track_m.toFixed(2)} m | uncertainty estimate ${path.uncertainty_m.toFixed(2)} m`:`Hold: ${result.reason.replaceAll("_"," ")}`);
    if(!result.corridor){
      if(lastPathPhase!=="hold"&&speak("Stop. Waiting for a clear path and reliable tracking."))lastPathPhase="hold";
    }else if(!result.corridor.turn_deg&&path?.phase!==lastPathPhase){
      const phrase=path?.phase==="following"?"Original path estimated aligned. Opening ahead.":path?.phase==="passing_obstacle"?"Return blocked. Check the opening ahead alongside the obstacle.":"Check the opening ahead.";
      if(speak(phrase))lastPathPhase=path?.phase;
    }
  }
  const cause=context?.cause;
  const explanation=corridorPhrases[cause]||result.reason.replaceAll("_"," ")+".";
  const range=Number.isFinite(context?.front_mm)?" Nearest reading ahead: "+Math.round(context.front_mm/10)+" cm.":"";
  const candidate=result.corridor;
  const side=candidate?.turn_deg?(candidate.turn_deg<0?"left":"right"):null;
  lastVoiceReport=explanation+(side?" Inspect "+side+".":"");
  if(voiceMode&&!navigating){
    showTurn(null);
    hold("Voice navigation paused. "+explanation);
    return;
  }
  if(!candidate||candidate.expires_ms<=now()){
    if(fixtureMode){
      fixtureCandidate=null;
      if(fixtureArm&&fixtureArm.spokenAt!==null&&!fixtureArm.used){
        fixtureArm.waitReason=explanation;
        say("fixtureStatus","Waiting. "+explanation);
      }
    }
    clearCorridorAt=0;
    showTurn(null);
    hold(explanation+range);
    if(!fixtureMode&&corridorHazards.has(cause)&&cause!==lastCorridorHazard&&!turnTarget&&!stopSpeaking){
      announceStop("Stop. "+explanation,cause);
    }
    return;
  }
  until=candidate.expires_ms;
  const turn=candidate.turn_deg;
  if(turn===0&&cause==="opening_ahead"){
    if(!clearCorridorAt)clearCorridorAt=performance.now();
    if(performance.now()-clearCorridorAt>=1500)lastCorridorHazard="";
  }else clearCorridorAt=0;
  if(!fixtureMode)showTurn(turn,candidate.expires_ms,evidence,cause);
  const preview=candidate.motor_preview;
  const previewMatches=turn<0?preview==="FWD":turn>0&&preview==="REV";
  if(fixtureCandidate?.motor_preview!==preview)fixtureCandidate=null;
  if(fixtureArm&&!fixtureArm.used&&turn===0)fixtureArm.waitReason="The engine saw an opening ahead and requested no turn.";
  if(previewMatches&&mayCueAfterTurn(completedTurn,turn,evidence)){
    say("motorPreview","Steering decision: "+preview+" · "+(turn<0?"left":"right")+".");
    if(fixtureMode)applyFixtureDecision(candidate,preview,sent);
  }else say("motorPreview","Motor preview: idle.");
  say("action",turn?(turn<0?"Inspect left":"Inspect right"):cameraOnly?"Inspect camera view ahead":"Opening detected ahead");
  say("reason",explanation+range+(cameraOnly?" Camera-only inspection. Check actual clearance.":" Observation only."));
}
function onOrientation(event){
  if(gpsMode&&event.absolute!==true)return;
  const next=cameraOrientation(event);
  if(!next){
    if(pose)permissionEpoch++;
    pose=null;
    say("orientation","Keep the rear camera pointed across the room.");
    return;
  }
  if(pose&&Math.abs(headingDelta(next.yaw,pose.yaw))>=3)movedAt=performance.now();
  pose=next;
  orientationAt=performance.now();
  if(mountPitch===null)mountPitch=pose.pitch;
  if(Math.abs(pose.pitch-mountPitch)>8){
    permissionEpoch++;
    showTurn(null);
    say("orientation","Restore the camera’s starting tilt.");
    return;
  }
  if(turnTarget){
    const progress=headingDelta(pose.yaw,turnTarget.yaw);
    if(turnReached(progress,turnTarget.degrees)){
      completedTurn={degrees:turnTarget.degrees,columns:turnTarget.columns,finishedAt:now()};
      turnTarget=null;
      movedAt=lastCueAt=performance.now();
      permissionEpoch++;
      showTurn(null);
      if(corridorMode)say("motorPreview","Motor preview: idle.");
      say("orientation","Turn measured. Checking the new view.");
    }else{
      const sign=Math.sign(turnTarget.degrees);
      const remaining=Math.max(0,Math.round(Math.abs(turnTarget.degrees)-sign*progress));
      say("orientation",remaining+"° "+(sign>0?"right":"left")+" remaining");
    }
  }else if(performance.now()-movedAt>=300){
    say("orientation","Phone orientation active.");
  }
}
function mask(blocked){
  $("mask").replaceChildren(...[0,1,2,3].map(i=>{
    const tile=document.createElement("span");
    tile.textContent=blocked?(blocked[i]?"Blocked":"No veto"):"Unknown";
    tile.className=blocked?.[i]?"near":"";
    return tile;
  }));
}
function grid(values=[]){
  let n=0;
  $("grid").replaceChildren(...Array.from({length:16},(_,i)=>{
    const tile=document.createElement("span"), mm=values[15-i];
    if(valid(mm))n++;
    tile.textContent=valid(mm)?(mm/10).toFixed(1):"—";
    tile.className=!valid(mm)?"unknown":mm<=1050?"near":"";
    return tile;
  }));
  say("zones",n+" / 16");
}
function controls(){
  const active=!!backend;
  $("start").disabled=!active||!!media;
  $("connect").disabled=!active||!!usb||!navigator.usb;
  $("init").disabled=!usb?.live||hasStream||usb.initialized||!$("off").checked;
  $("calibrate").disabled=!usb?.live||!hasStream||!!samples;
  $("reference").hidden=$("fixture").hidden=!local;
  $("fixture").disabled=!active||!!media||!!usb;
  $("reference").disabled=!media||!$("consent").checked||analyzing;
  $("analyze").disabled=!media||!$("consent").checked||(local&&!reference&&!analyzing);
  say("analyze",analyzing?"Pause analysis":"Start analysis");
}
async function unlock(token=$("token").value.trim()){
  access=token;
  try{
    const info=await post("status");
    // Use receive time so a slow cold start can't stamp frames in the future.
    offset=info.server_ms-(performance.timeOrigin+performance.now());
    scan=scanId();
    backend=info.backend;local=backend==="Local comparison";
    $("gate").hidden=true;
    say("backend",backend);
    say("privacy",privateLocal?"Camera frames are analyzed locally on the laptop.":local?"Send snapshots to the laptop for this stationary test.":"Send camera frames to AWS Rekognition for billable analysis.");
    say("hint",local?"Set the empty view with the box removed. Start analysis and introduce the box without moving the camera.":"Camera analysis runs automatically while the page is visible.");
    if(!navigator.usb)say("usbInfo","WebUSB unavailable. Open in Android Chrome on localhost or HTTPS.");
    controls();
    return true;
  }catch(e){
    access="";backend="";$("gate").hidden=false;
    say("note",e.message);controls();
    return false;
  }
}
function showVision(v){
  const prior=photo;
  photo=v;
  mask(v.problem?null:v.blocked);
  const names=[...new Set((v.objects||[]).map(x=>x.name))];
  const changed=v.tiles?.length;
  const label=v.problem?v.problem.replaceAll("_"," "):changed?changed+" changed cells":
    names.length?names.join(", "):local?"No change from reference":"No localized object";
  say("detection",label+" · "+Math.max(0,now()-v.at_ms)+" ms at receipt");
  if(v.problem||v.blocked.some(Boolean)){
    if(prior&&(prior.problem!==v.problem||prior.blocked.some((item,i)=>item!==v.blocked[i])))
      permissionEpoch++;
    hold("New camera evidence. Waiting for paired readings.");
  }
}
function paint(){
  pen.drawImage(raw,0,0);
  if(!photo)return;
  pen.fillStyle="rgba(255,140,60,.38)";
  for(const cell of photo.tiles||[])pen.fillRect(cell%4*128,Math.floor(cell/4)*96,128,96);
  pen.strokeStyle="#ffa659";pen.lineWidth=3;
  for(const o of photo.objects||[])pen.strokeRect(o.left*512,o.top*384,(o.right-o.left)*512,(o.bottom-o.top)*384);
  pen.strokeStyle="rgba(255,255,255,.65)";pen.lineWidth=1;
  for(let i=1;i<4;i++){pen.beginPath();pen.moveTo(128*i,0);pen.lineTo(128*i,384);pen.stroke();}
}
function drawCamera(epoch){
  if(!media||epoch!==run)return;
  const w=video.videoWidth,h=video.videoHeight;
  if(w&&h){
    const scale=Math.max(512/w,384/h);
    ctx.drawImage(video,(512-w*scale)/2,(384-h*scale)/2,w*scale,h*scale);
    lastFrame=now();framePose=pose;paint();
  }
  video.requestVideoFrameCallback(()=>drawCamera(epoch));
}
async function start(){
  const epoch=run;
  try{
    $("start").disabled=true;
    if(!navigator.mediaDevices||!video.requestVideoFrameCallback)throw Error("Use current Android Chrome on localhost or HTTPS.");
    const stream=await navigator.mediaDevices.getUserMedia({audio:false,video:{facingMode:{exact:"environment"},width:{ideal:960},height:{ideal:720}}});
    if(epoch!==run){stream.getTracks().forEach(t=>t.stop());return;}
    media=stream; video.srcObject=stream;
    stream.getVideoTracks()[0].onended=stop;
    await video.play();
    if(epoch!==run)return;
    $("blank").hidden=true;photo=null;mask();say("visionState","Preview");
    say("detection","Live preview • analysis paused");
    drawCamera(epoch);
  }catch(e){stop();say("detection","Rear camera unavailable. "+e.message);}
  controls();
}
function pause(silence=false){
  photoEpoch++;permissionEpoch++;analyzing=false;photo=null;mask();
  if(silence&&voice)speechSynthesis.cancel();
  pendingTurn=null;
  releaseFixture();
  stopSpeaking=false;
  stopSpokenAt=-Infinity;
  turnTarget=null;
  showTurn(null);
  hold("Camera analysis paused.");say("visionState",media?"Preview":"Off");controls();
}
async function analyze(learn=false){
  const epoch=photoEpoch;
  if(!media||!$("consent").checked||(!learn&&!analyzing))return;
  if(!lastFrame||now()-lastFrame>350||lastFrame===lastImage){
    permissionEpoch++;
    hold("Waiting for a new camera frame.");
    if(learn||analyzing)setTimeout(()=>{if(epoch===photoEpoch)analyze(learn);},150);
    return;
  }
  lastImage=lastFrame;
  const stamp=lastImage;
  if(learn){$("reference").disabled=true;reference=false;scan=scanId();}
  try{
    const quality=local ? 0.78 : 0.67;
    const v=await post("vision",{scan,at_ms:stamp,yaw_deg:framePose?.yaw??0,
      image_b64:raw.toDataURL("image/jpeg",quality).split(",")[1],reference:learn});
    if(epoch!==photoEpoch)return;
    if(!v.stored||now()-stamp>=1200)throw Error(v.problem||"Frame expired. Retry with a stable connection.");
    showVision(v);
    if(cameraOnly&&navigating)await cameraGuide(v,epoch);
    if(learn)reference=v.problem==="reference_saved";
    if(v.problem==="scene_changed"||v.problem==="need_reference"){
      reference=false;pause();say("detection","Scene changed substantially. Set a new empty view.");
    }
    say("visionState",analyzing?"Analyzing":"Preview");
  }catch(e){
    if(epoch!==photoEpoch)return;
    if(cameraOnly){photo=null;mask();pathHold("Camera analysis temporarily unavailable.");say("detection",e.message);}
    else {pause();say("detection",e.message);}
  }
  controls();
  if(analyzing&&epoch===photoEpoch)setTimeout(()=>{if(epoch===photoEpoch)analyze();},Math.max(30,(local?300:625)-(now()-stamp)));
}
async function fixture(){
  const epoch=run;
  $("fixture").disabled=true;
  const id=scanId();$("blank").hidden=true;
  try{
    ctx.fillStyle="#bbc9d3";ctx.fillRect(0,0,512,384);
    const sample=ref=>post("vision",{scan:id,at_ms:now(),image_b64:raw.toDataURL("image/jpeg",.88).split(",")[1],reference:ref});
    const a=await sample(true);
    if(epoch!==run||media)return;
    if(a.problem!=="reference_saved")throw Error("Reference capture failed");
    ctx.fillStyle="#693e21";ctx.fillRect(40,112,188,185);
    ctx.fillStyle="#9c673c";ctx.fillRect(40,112,188,44);
    ctx.fillStyle="#e5b37c";ctx.fillRect(120,112,24,185);
    const b=await sample(false);
    if(epoch!==run||media)return;
    if(!b.stored)throw Error("Fixture analysis failed");
    showVision(b);paint();say("visionState","JPEG test");
    say("detection","Test image • "+b.tiles.length+" changed cells • "+b.age_ms+" ms");
    hold("Stationary box test only. No USB data was simulated.");
  }catch(e){say("detection",e.message);}
  controls();
}

function lineReceived(line){
  const part=decoder.feed(line,now());
  if(!part)return;
  const {row,timing}=part;
  if(!hasStream){
    hasStream=true;say("usbState","Receiving");
    say("usbInfo",timing==="device"?"Schema 2 • board timestamps":"Plain text • USB arrival times only. Direction disabled.");controls();
  }
  if(row.kind==="vl53l0x"){
    latestFloor=part;
    const mm=row.timeout===false&&valid(row.raw_mm)&&row.raw_mm<=2000?row.raw_mm:null;
    say("floor",mm?(mm/10).toFixed(1)+" cm":"Unknown");
    if(!mm||(baseline&&Math.abs(mm-baseline)>=150)){
      permissionEpoch++;
      turnTarget=null;
      showTurn(null);
      hold(mm?"Floor distance changed. Check for a step or drop.":"Floor return missing.");
    }
    if(samples){
      if(mm>=100)samples.push(mm);else samples=[];
      say("calState",samples.length+" / 15 readings");
      if(samples.length===15){
        samples.sort((a,b)=>a-b);
        baseline=samples[14]-samples[0]<=60?samples[7]:null;
        samples=autoMode&&!baseline?[]:null;
        if(autoMode&&baseline)sessionStorage.setItem(floorKey,String(baseline));
        say("calState",baseline?"Baseline "+baseline/10+" cm":"Unstable floor. Hold still and retry.");
        controls();
      }
    }
    return;
  }
  const gap=frontAt?part.now-frontAt:null;
  frontAt=part.now;grid(row.raw_mm);
  if(fixtureMode){
    const middle=row.raw_mm.every(value=>!valid(value)||value>=350);
    const open=left=>row.raw_mm.every((value,i)=>(i%4>=2)!==left||(valid(value)&&value>=1500));
    fixtureDepth={left:middle&&open(true),right:middle&&open(false)};
  }
  say("timing","Mounted view • 180° correction"+(gap?" • "+gap+" ms between grids ("+(1000/gap).toFixed(1)+" Hz)":""));
  const floor=latestFloor;
  if(row.raw_mm.some(mm=>valid(mm)&&mm<350)){
    permissionEpoch++;
    turnTarget=null;
    showTurn(null);
  }
  if(!row.raw_mm.every(valid))hold("Incomplete depth grid. Camera evidence stays visible.");
  else if(!baseline)hold("Measure a stable floor baseline.");
  else if(!$("aligned").checked)hold("Check the camera and grid alignment.");
  else hold("Waiting for a paired decision.");
  // Let AWS evaluate each available sensor pair independently of camera inference.
  // The guide still withholds directions when the camera is unavailable or invalid.
  if(localHardware&&!navigating)return;
  if(!analyzing||!floor||floor.timing!==timing||part.now-floor.now>150||usbBusy)return;
  const revision=++permissionEpoch;
  const level=pose&&mountPitch!==null?Math.abs(pose.pitch-mountPitch)<=8:mountPitch===null;
  const sample={scan,at_ms:floor.now,timing,front:row,floor:floor.row,
    yaw_deg:pose?.yaw??0,aligned:$("aligned").checked&&level,baseline_mm:baseline,
    mode:corridorMode?"corridor":"bench",orientation_available:!!pose};
  const sent=performance.now();
  const stepCount=pathTracker.steps;
  const trackingDetour=gpsMode&&gpsNavigator.detour;
  if(gpsMode){
    const goal=gpsNavigator.goal(Date.now());
    sample.gps_tracking=true;
    sample.gps_goal=goal?{...goal,at_ms:Math.round(goal.at_ms+offset)}:null;
    sample.orientation_available=!!pose&&performance.now()-orientationAt<=500;
  }
  if(indoorMode){sample.indoor_tracking=true;sample.indoor_distance_m=indoorPlan.length;}
  if(pathMode||trackingDetour||indoorMode){
    sample.path_tracking=true;
    sample.path_pose=pathTracker.snapshot(sent,now());
  }
  usbBusy=true;
  post("guide",sample).then(result=>{
    if(revision!==permissionEpoch)return;
    if((pathMode||trackingDetour||indoorMode)&&(!pathTracker.snapshot(performance.now(),now()).valid||pathTracker.steps!==stepCount)){
      return pathHold("Position changed. Waiting for fresh path guidance.");
    }
    if(pose&&Math.abs(headingDelta(pose.yaw,sample.yaw_deg))>4){
      showTurn(null);
      return hold("Checking the new direction.");
    }
    say("timing","Grid "+(gap?(1000/gap).toFixed(1)+" Hz":"live")+(localHardware?" · Local decision ":" · AWS decision ")+Math.round(performance.now()-sent)+" ms");
    const columns=Array.from({length:4},(_,i)=>{
      const ranges=row.raw_mm.filter((range,j)=>j%4===3-i&&valid(range));
      return ranges.length?Math.min(...ranges):null;
    });
    const evidence=Number.isFinite(result.camera_at_ms)?{cameraAt:result.camera_at_ms,columns}:null;
    if(corridorMode){
      showCorridor(result,evidence,sent);
      return;
    }
    if(result.action==="HOLD"){
      showTurn(result.scan_turn_deg,result.scan_expires_ms,evidence);
      return hold(result.reason.replaceAll("_"," "));
    }
    if(timing!=="device"||!result.expires_ms||now()>=result.expires_ms||!photo||now()-photo.at_ms>=1200)return hold("Measurements expired.");
    until=result.expires_ms;
    showTurn(result.action==="POINT"?result.turn_deg:null,result.expires_ms,evidence);
    say("action",result.action==="POINT"?(result.turn_deg>0?"Right opening":"Left opening"):"Forward opening");
    say("reason","Observation only. Recheck from a stationary position.");
  }).catch(()=>{if(revision===permissionEpoch){if(pathMode||gpsMode)pathHold("Connection lost.");else hold("Connection lost.");}}).finally(()=>{usbBusy=false;});
}
async function connectUSB(device){
  const epoch=run, Transport=relayMode?BenchRelay:bleMode?BenchBLE:BenchUSB, port=new Transport(line=>{if(epoch===run)lineReceived(line);},()=>{
    if(epoch===run){stop();say("usbInfo",bleMode?"Bluetooth disconnected. Reconnect Sarathi-Sensors.":"USB disconnected. Reconnect the ESP32.");}
  });
  usb=port;decoder=new Records(scanId());controls();
  try{
    await port.connect(device);
    if(epoch!==run){await port.close();return;}
    if(!hasStream){
      say("usbState","Connected");
      say("usbInfo",autoMode?"Waiting for the ESP32 sensor stream.":"Waiting for ranges. If the bench board is silent, check the battery box and initialize sensors once.");
    }
  }catch(e){if(epoch===run){usb=null;say("usbInfo","Connection failed. "+e.message);}}
  controls();
  return usb===port&&port.live;
}
function stop(){
  run++;pause(true);
  voiceControl?.stop();
  navigating=false;
  if(gpsMode)stopGps();
  if(indoorMode)stopIndoor();
  pathTracker.reset();
  const port=usb;usb=null;port?.close();
  if(media)media.getTracks().forEach(t=>t.stop());
  video.srcObject=null;media=null;
  hasStream=false;reference=false;lastFrame=lastImage=frontAt=0;
  latestFloor=samples=baseline=null;
  pose=framePose=null;mountPitch=null;lastCueAt=lastSpoken=0;lastTurn=0;
  completedTurn=null;
  lastCorridorHazard="";clearCorridorAt=0;
  if(backend)scan=scanId();
  for(const k of ["consent","off","aligned"])$(k).checked=false;
  pen.clearRect(0,0,512,384);ctx.clearRect(0,0,512,384);$("blank").hidden=false;
  say("usbState","Offline");say("visionState","Off");
  say("detection","Camera and analysis stopped.");say("floor","Unknown");
  say("orientation","Waiting for phone orientation.");
  say("calState","Measure again after reconnecting.");say("timing","Mounted view • 180° correction");
  say("usbInfo","USB closed. Keep the motor battery disconnected.");
  hold("Camera and USB stopped.");grid();controls();
}
const phoneAccessKey="sarathi-phone-access";
const floorKey="sarathi-phone-floor";
const usbFilter={vendorId:0x303a,productId:0x1001};
async function probeUSB(){
  if(starting)return;
  if(!navigator.usb){say("note","WebUSB is unavailable. Open this link in Google Chrome for Android.");return;}
  try{
    const device=await navigator.usb.requestDevice({filters:[]});
    const id=[device.vendorId,device.productId].map(n=>n.toString(16).padStart(4,"0")).join(":");
    if(device.vendorId!==usbFilter.vendorId||device.productId!==usbFilter.productId){
      say("note",`Android detected ${device.productName||"a USB device"} (${id}), but the flashed ESP32 is expected at 303a:1001. Select the ESP32 instead.`);return;
    }
    say("note",`ESP32 detected (${id}). Opening the connection.`);
    await connectCloud(true,device);
  }catch(e){
    say("note",e.name==="NotFoundError"?"No USB device selected in the unrestricted browser chooser. Check Android USB host mode and try again without changing the cable.":e.message||"USB diagnosis failed.");
  }
}
async function connectCloud(fromTap,authorizedDevice=null){
  if(starting||document.hidden)return;
  const token=$("token").value.trim()||sessionStorage.getItem(phoneAccessKey)||"";
  if(!token&&!privateLocal){$("gate").hidden=false;return;}
  starting=true;
  $("unlock").disabled=true;
  try{
    // Request the USB chooser directly from the click, before network or speech.
    // WebUSB requires transient user activation and the server may respond slowly.
    let selectedDevice=authorizedDevice||(usb?.live?usb.device:null);
    if(fromTap&&!cameraOnly&&!relayMode&&!selectedDevice){
      if(bleMode){say("note","Select Sarathi-Sensors in the Bluetooth chooser.");selectedDevice=await BenchBLE.choose();}
      else{say("note","Select the ESP32 USB JTAG/serial debug unit in the browser chooser.");
      if(!navigator.usb)throw Error("Open this page in Google Chrome on Android to connect the ESP32.");
      selectedDevice=await navigator.usb.requestDevice({filters:[usbFilter]});}
    }
    if(fromTap){
      say("note","");
      if(typeof window.DeviceOrientationEvent?.requestPermission==="function"){
        window.DeviceOrientationEvent.requestPermission().catch(()=>{});
      }
      voice="speechSynthesis" in window;
      speak("Starting Sarathi.");
    }
    if(!await unlock(token)){
      sessionStorage.removeItem(phoneAccessKey);
      return;
    }
    sessionStorage.setItem(phoneAccessKey,token);
    $("token").value="";
    if(voiceMode)$("token").hidden=true;
    if(privateLocal&&backend!=="Local YOLO11n camera test")throw Error("Open the dedicated local test server.");
    if(!cameraOnly){
    if(!relayMode&&!bleMode&&!navigator.usb)throw Error("Open this page in Android Chrome to connect the ESP32.");
    const devices=bleMode||relayMode?[]:await navigator.usb.getDevices();
    const device=selectedDevice||devices.find(item=>item.vendorId===usbFilter.vendorId&&item.productId===usbFilter.productId);
    if(!device&&!relayMode)throw Error("Tap Connect to grant access to the USB ESP32.");
    $("consent").checked=true;
    $("off").checked=true;
    $("aligned").checked=!localHardware;
    voice="speechSynthesis" in window;
    if(!usb?.live){
      const saved=localHardware?NaN:Number(sessionStorage.getItem(floorKey));
      if(saved>=100&&saved<=2000){
        baseline=saved;
        say("calState","Saved floor baseline "+saved/10+" cm");
      }else{
        samples=[];
        say("calState","Measuring the floor. Keep the mounted cane still.");
      }
      if(!await connectUSB(device))throw Error("Tap Connect to retry USB. Check the ESP32 cable.");
      const port=usb;
      setTimeout(async()=>{
        if(localHardware||usb!==port||!port?.live||hasStream)return;
        try{await port.initialize(()=>usb===port&&!hasStream&&!document.hidden);}
        catch(e){if(usb===port)say("usbInfo",e.message);}
      },1200);
    }
    }else{
      $("consent").checked=true;voice="speechSynthesis" in window;
      if(backend!=="Local YOLO11n camera test")throw Error("Open the dedicated phone-only test server.");
    }
    if(!media)await start();
    if(!media)throw Error("Tap Connect to retry and allow the rear camera.");
    if(!analyzing){analyzing=true;photoEpoch++;analyze();}
    $("gate").hidden=true;
    if(voiceMode){
      const startListening=()=>{if(!document.hidden&&media)voiceControl.start();};
      // Start listening after the announcement so Chrome cannot hear its own prompt.
      if(fromTap||!speak("Sarathi ready. Say Sarathi, navigate.",startListening,startListening))
        startListening();
    }
  }catch(e){
    $("gate").hidden=false;
    say("note",e.name==="NotFoundError"&&!cameraOnly&&!bleMode
      ?"No ESP32 USB device selected. Open in Google Chrome, reconnect using a data-capable USB-C OTG adapter, then select USB JTAG/serial debug unit. If the chooser is empty, verify Android detects the device."
      :e.message||"Tap Connect to retry.");
  }finally{
    starting=false;
    $("unlock").disabled=false;
  }
}
$("unlock").onclick=()=>autoMode?connectCloud(true):unlock();
$("token").onkeydown=event=>{if(event.key==="Enter")$("unlock").click();};
$("start").onclick=start;
$("fixture").onclick=fixture;
$("reference").onclick=()=>analyze(true);
$("analyze").onclick=()=>{
  if(analyzing)return pause();
  analyzing=true;photoEpoch++;controls();analyze();
};
$("connect").onclick=connectUSB;
$("init").onclick=async()=>{
  if(!$("off").checked||!usb||hasStream)return;
  $("init").disabled=true;
  const port=usb;
  try{
    await port.initialize(()=>usb===port&&$("off").checked&&!hasStream);
    if(usb===port&&!hasStream)say("usbInfo","Sensor initialization sent. Waiting for readings.");
  }catch(e){if(usb===port)say("usbInfo",e.message);}
  controls();
};
$("calibrate").onclick=()=>{
  permissionEpoch++;baseline=null;samples=[];controls();hold("Collecting floor readings.");
};
$("off").onchange=controls;
$("aligned").onchange=()=>{permissionEpoch++;hold("Waiting for a new sample.");};
$("consent").onchange=()=>{
  if(!$("consent").checked){pause();reference=false;scan=scanId();}
  controls();
};
$("stop").onclick=stop;
window.addEventListener("deviceorientation",onOrientation);
if(gpsMode)window.addEventListener("deviceorientationabsolute",onOrientation);
window.addEventListener("devicemotion",event=>{
  if(!(pathMode||indoorMode&&(navigating||indoorPaused||indoorRecording)||gpsMode&&gpsNavigator.detour)||!pathTracker.active)return;
  const time=performance.now();
  const before=pathTracker.steps;
  pathTracker.ingest(event.accelerationIncludingGravity,time-orientationAt<=500&&pose&&Math.abs(pose.pitch-mountPitch)<=8?pose.yaw:NaN,time);
  if(indoorRecording&&before!==pathTracker.steps)say("recordStatus",`Recording: ${Math.hypot(pathTracker.x,pathTracker.y).toFixed(2)} m estimated displacement; ${pathTracker.steps} steps.`);
});
if(pathMode){
  $("pathControls").hidden=false;
  $("pathStart").onclick=async()=>{
    try{
      if(typeof window.DeviceMotionEvent?.requestPermission==="function"&&await window.DeviceMotionEvent.requestPermission()!=="granted"){say("pathStatus","Motion permission is required.");return;}
    }catch{say("pathStatus","Motion permission unavailable.");return;}
    const time=performance.now();
    if(!pose||time-orientationAt>500||!pathTracker.start(pose.yaw,Number($("stride").value),time)){say("pathStatus","Fresh orientation and measured step length required.");return;}
    permissionEpoch++;pendingTurn=turnTarget=completedTurn=null;
    lastPathPhase="";navigating=true;scan=scanId();
    voice="speechSynthesis" in window;
    say("pathStatus","Reference path saved. Waiting for fresh measurements.");
  };
}
$("voice").disabled=!("speechSynthesis" in window);
$("voice").onclick=()=>{
  voice=!voice;
  lastTurn=lastSpoken=0;
  say("voice",voice?"Mute voice":"Enable voice");
  if(voice)speak("Voice enabled for stationary cane turns.");
  else speechSynthesis.cancel();
};
window.addEventListener("pagehide",stop);
document.addEventListener("visibilitychange",()=>{
  if(document.hidden&&(media||usb))stop();
  else if(autoMode&&!document.hidden&&sessionStorage.getItem(phoneAccessKey))connectCloud(false);
});
navigator.usb?.addEventListener("connect",()=>{
  if(autoMode&&sessionStorage.getItem(phoneAccessKey)&&!usb?.live)connectCloud(false);
});
setInterval(()=>{
  const t=now();
  if((pathMode||indoorMode&&navigating||gpsMode&&gpsNavigator.detour)&&pathTracker.active&&!pathTracker.snapshot(performance.now(),t).valid){
    pathTracker.valid=false;pathHold("Path tracking lost. Restart after establishing a reference.");
  }
  if(gpsMode&&navigating&&(!gpsNavigator.goal(Date.now())||performance.now()-orientationAt>500))pathHold("Waiting for precise GPS and absolute heading.");
  if(until&&t>=until){if(pathMode||gpsMode||indoorMode)pathHold("Waiting for fresh readings.");else hold("Waiting for fresh readings.");}
  if(scanUntil&&performance.now()>=scanUntil)showTurn(null);
  if(analyzing&&photo&&t-photo.at_ms>=1200){permissionEpoch++;photo=null;mask();hold("Camera frame expired.");say("detection","Waiting for fresh image.");}
  if(frontAt&&t-frontAt>=2000){grid();say("usbState","Grid stale");hold("No fresh front grid.");}
  else if(frontAt)say("usbState","Receiving");
  if(latestFloor&&t-latestFloor.now>=1200){say("floor","Unknown");latestFloor=null;if(samples)samples=[];hold("No fresh floor reading.");}
},100);
const sharedAccess=new URLSearchParams(location.hash.slice(1)).get("access");
autoMode=location.protocol==="https:";
document.body.classList.toggle("cloud",autoMode);
if(sharedAccess){
  history.replaceState(null,"",location.pathname+location.search);
  $("token").value=sharedAccess;
}
grid();mask();
if(corridorMode){
  say("modeLabel","CORRIDOR TEST • OBSERVATION ONLY");
  $("motorPreview").hidden=false;
  say("motorPreview","Motor preview: idle.");
  say("accessHelp","Keep motor power off. Stand still over a flat floor while connecting. The phone sends camera, orientation and range data to the AWS test engine.");
}
if(voiceMode){
  document.body.classList.toggle("voice-app",true);
  say("unlock","Allow access");
  $("voiceNavigation").hidden=false;
  say("modeLabel","VOICE NAVIGATION");
  say("benchFooter","Corridor observations only. Keep motor power off.");
  say("accessHelp","Allow Android Chrome to use the camera, microphone, and ESP32. Camera frames go to AWS. Speech recognition may use Chrome’s online speech service.");
  if(!localHardware)for(const section of document.querySelectorAll(".diagnostics"))section.setAttribute("inert","");
  voiceControl=new CaneVoice(message=>{
    say("listening",message);
    if(message.startsWith("Microphone permission needed")){
      $("gate").hidden=false;
      say("note",message);
    }
  },command=>{
    if(command.kind==="repeat"){speak(lastVoiceReport);return;}
    if(command.kind==="pause"&&indoorMode){pauseIndoor();return;}
    if(command.kind==="resume"&&indoorMode){resumeIndoor();return;}
    if(command.kind==="stop"||command.kind==="pause"){
      if(indoorMode){stopIndoor();speak("Indoor route stopped.");return;}
      if(gpsMode){stopGps();speak("Navigation stopped.");return;}
      navigating=false;
      pathTracker.reset();
      pendingTurn=turnTarget=null;
      permissionEpoch++;
      hold("Voice navigation paused.");
      speak("Navigation paused.");
      return;
    }
    if(command.kind==="status"){
      if(indoorMode){
        const location=pathTracker.active?indoorPlan.position(pathTracker.x,pathTracker.y):null;
        speak(navigating&&Number.isFinite(indoorRemaining)?`Estimated grid position ${location?.x.toFixed(1)}, ${location?.y.toFixed(1)} metres. ${indoorRemaining.toFixed(1)} metres remaining. ${lastVoiceReport}`:$("indoorStatus").textContent);return;
      }
      const goal=gpsMode&&gpsNavigator.goal(Date.now());
      speak(goal?`${Math.round(goal.remaining_m)} metres remaining. ${lastVoiceReport}`:lastVoiceReport);
      return;
    }
    if(indoorMode){
      if(command.kind==="mark_start")recordIndoorStart();
      else if(command.kind==="mark_destination")recordIndoorDestination();
      else if(command.kind==="navigate"&&!command.target)startIndoor();
      else speak("Tap the floor grid to mark the start and destination, then say Sarathi start indoor navigation.");
      return;
    }
    if(gpsMode){
      if(command.target){$("gpsDestination").value=command.target;searchGps();}
      else if(command.kind==="choose")selectGps(command.choice-1);
      else speak("Say Sarathi navigate to a destination, or enter one on screen.");
      return;
    }
    if(command.kind!=="navigate"&&command.kind!=="resume")return;
    if(pathMode&&!pathTracker.active){speak("Face the intended direction and tap Start straight path test.");return;}
    navigating=true;
    completedTurn=null;
    lastCorridorHazard="";
    say("destination",command.target?"Requested destination: "+command.target+". Landmark tracking unavailable.":"Corridor observation active.");
    speak(command.target?"I heard "+command.target+". I can report openings and obstacles, but I cannot locate that destination yet.":"Corridor observation active.");
  });
}
if(fixtureMode){
  $("motorFixture").hidden=false;
  say("modeLabel","STAND TEST • MOTOR ENABLE");
  say("accessHelp","For a secured stand only. Connect with motor power off and keep the cutoff within reach.");
  say("benchFooter","This stand test can drive the raised wheel once per request. The AA pack switch is the hardware cutoff.");
  const enable=$("fixtureEnable");
  $("testVoice").onclick=()=>{
    if(fixtureBusy||fixtureArm){
      say("voiceTestStatus","Cancel the steering request before testing voice.");
      return;
    }
    if(!("speechSynthesis" in window)){
      say("voiceTestStatus","Speech unavailable. Open the page in Android Chrome.");
      return;
    }
    voice=true;
    if(speak("Stop. Voice test.",
      ()=>say("voiceTestStatus","Android reports that the phrase finished. The wheel was not commanded."),
      ()=>say("voiceTestStatus","Speech failed. Check media volume and Android text-to-speech."))){
      say("voiceTestStatus","Playing the voice test.");
    }else say("voiceTestStatus","Speech is busy. Try again when it finishes.");
  };
  enable.onclick=()=>{
    if(fixtureArm||fixtureBusy)releaseFixture("Pulse cancelled. Verify the wheel is idle.");
    else armFixture();
  };
  window.addEventListener("blur",()=>releaseFixture());
}
if(privateLocal){
  $("gate").hidden=false;$("token").hidden=true;
  $("unlock").onclick=()=>connectCloud(true);
  if(localHardware&&!bleMode&&!relayMode){$("usbProbe").hidden=false;$("usbProbe").onclick=probeUSB;}
  document.body.classList.add(localHardware?"hardware-test":"camera-test");
  say("accessHelp",bleMode?"Power ESP32 through your phone USB-C cable; connect Sarathi-Sensors over Bluetooth. Keep motor battery disconnected. Verify floor and camera alignment.":localHardware?"Connect ESP32 with a USB-C data/OTG cable. Keep motor battery disconnected. Verify floor calibration and sensor alignment.":indoorMode?"Allow rear camera, microphone and motion access. Stand at the marked start and face the destination. No GPS or ESP32 is required.":"Allow rear camera, precise location and motion access. No ESP32 is required. Use a sighted observer.");
}else if(autoMode){
  if(sharedAccess||sessionStorage.getItem(phoneAccessKey)){
    $("gate").hidden=true;
    connectCloud(false);
  }else $("gate").hidden=false;
}else{
  $("accessHelp").hidden=true;
  unlock();
}
function readGps(position){
  return {lng:position.coords.longitude,lat:position.coords.latitude,accuracy:position.coords.accuracy,timestamp:position.timestamp};
}
function gpsError(){
  gpsFix=null;
  if(gpsNavigator.route)gpsNavigator.update(null,Date.now());
  permissionEpoch++;
  say("gpsStatus","Location unavailable. Enable precise location.");
  if(navigating)pathHold("GPS unavailable.");
}
function refreshGps(position){
  const fix=readGps(position);
  if(!usableFix(fix,Date.now()))return gpsError();
  if(gpsFix&&fix.timestamp<gpsFix.timestamp)return;
  gpsFix=fix;
  if(!gpsNavigator.route){say("gpsStatus",`GPS accuracy approximately ${Math.round(fix.accuracy)} m.`);return;}
  const status=gpsNavigator.update(fix,Date.now());permissionEpoch++;
  say("gpsStatus",`${status.replaceAll("_"," ")} | GPS accuracy ${Math.round(fix.accuracy)} m`);
  if(status==="arrived"){
    navigating=false;pathTracker.reset();pendingTurn=turnTarget=null;
    if(gpsWatch!==null)navigator.geolocation.clearWatch(gpsWatch);gpsWatch=null;
    hold("Near destination. Check the surroundings.");
    speak("You are near the destination. Verify your surroundings.");
    return;
  }
  if(status==="route_end")pathHold("Mapped route ends here. Destination location needs independent confirmation.");
  else if(status!=="walking")pathHold("GPS route deviation or location unavailable.");
  if(gpsNavigator.needsReroute(Date.now())&&!gpsPlanning&&gpsDestination){
    gpsNavigator.lastReroute=Date.now();planGps(gpsDestination,true);
  }
}
async function gpsPosition(){
  if(!navigator.geolocation)throw Error("Geolocation unavailable.");
  if(gpsWatch===null)gpsWatch=navigator.geolocation.watchPosition(refreshGps,gpsError,{enableHighAccuracy:true,maximumAge:0,timeout:12000});
  if(!usableFix(gpsFix,Date.now())){
    const position=await new Promise((resolve,reject)=>navigator.geolocation.getCurrentPosition(resolve,reject,{enableHighAccuracy:true,maximumAge:0,timeout:15000}));
    gpsFix=readGps(position);
  }
  if(!usableFix(gpsFix,Date.now()))throw Error("Wait for a more accurate GPS fix outdoors.");
  return gpsFix;
}
function stopGps(){
  gpsEpoch++;gpsPlanning=false;navigating=false;gpsNavigator.reset();gpsDestination=null;gpsPlaces=[];gpsFix=null;
  if(gpsWatch!==null)navigator.geolocation.clearWatch(gpsWatch);gpsWatch=null;
  permissionEpoch++;pathTracker.reset();pendingTurn=turnTarget=completedTurn=null;
  $("gpsChoices").replaceChildren();say("gpsStatus","Navigation stopped.");say("gpsInstruction","");hold("Navigation stopped.");
}
async function searchGps(){
  const query=$("gpsDestination").value.trim();
  if(!query){say("gpsStatus","Enter a destination.");return;}
  stopGps();const epoch=gpsEpoch;gpsPlanning=true;
  say("gpsStatus","Getting precise location and finding destinations.");
  try{
    const fix=await gpsPosition();if(epoch!==gpsEpoch)return;
    const result=await post("route",{action:"search",provider:routeProvider,origin:[fix.lng,fix.lat],destination:query});
    if(epoch!==gpsEpoch)return;
    gpsPlaces=result.places||[];
    if(!gpsPlaces.length){say("gpsStatus","No matching destination. Try a more specific name.");return;}
    $("gpsChoices").replaceChildren(...gpsPlaces.map((place,index)=>{
      const button=document.createElement("button");button.type="button";button.textContent=`${index+1}. ${place.label}`;
      button.onclick=()=>selectGps(index);return button;
    }));
    say("gpsStatus","Choose a destination to calculate a pedestrian route.");
    speak("Choose a destination. "+gpsPlaces.map((p,i)=>`Option ${i+1}, ${p.label}`).join(". "));
  }catch(e){if(epoch===gpsEpoch)say("gpsStatus",e.message||"Destination lookup failed.");}
  finally{if(epoch===gpsEpoch)gpsPlanning=false;}
}
function selectGps(index){
  if(gpsPlanning||!gpsPlaces[index])return;
  planGps(gpsPlaces[index],false);
}
async function planGps(place,reroute){
  if(localHardware&&!reroute&&(!usb?.live||!hasStream||!baseline||!$("aligned").checked||latestFloor?.timing!=="device")){say("gpsStatus","Wait for schema 2 USB readings, floor calibration and alignment confirmation.");return;}
  const epoch=++gpsEpoch;gpsPlanning=true;navigating=false;permissionEpoch++;
  pendingTurn=turnTarget=completedTurn=null;
  if(!reroute)pathTracker.reset();
  say("gpsStatus",reroute?"Updating the walking route.":"Calculating a pedestrian route.");hold("Waiting for route.");
  try{
    const fix=await gpsPosition();if(epoch!==gpsEpoch)return;
    const route=await post("route",{action:"plan",provider:routeProvider,origin:[fix.lng,fix.lat],destination:place.point,place_id:place.place_id});
    if(epoch!==gpsEpoch)return;
    const latest=usableFix(gpsFix,Date.now())?gpsFix:fix;
    gpsNavigator.setRoute(route,latest,Date.now());pathTracker.reset();
    gpsDestination=place;gpsPlaces=[];$("gpsChoices").replaceChildren();navigating=true;lastPathPhase="";gpsSpokenStep=-1;
    say("destination",place.label);say("gpsStatus",`Walking route to ${place.label}. ${Math.ceil(route.duration_s/60)} min estimated.`);
    speak(reroute?"Walking route updated.":`Walking route to ${place.label} ready. Face the route direction.`);
  }catch(e){if(epoch===gpsEpoch){
    say("gpsStatus",e.message||"Routing unavailable.");
    navigating=reroute&&!!gpsNavigator.route;
    pathHold(reroute?"Route update failed. Waiting for a reliable route fix.":"Route unavailable. Try finding the destination again.");
  }}
  finally{if(epoch===gpsEpoch)gpsPlanning=false;}
}
if(gpsMode){
  $("gpsControls").hidden=false;
  $("gpsProvider").value=routeProvider;$("gpsAttribution").hidden=routeProvider!=="google";
  $("gpsProvider").onchange=()=>{stopGps();routeProvider=$("gpsProvider").value;$("gpsAttribution").hidden=routeProvider!=="google";};
  $("gpsSearch").onclick=searchGps;$("gpsStop").onclick=()=>{stopGps();speak("Navigation stopped.");};
  $("gpsDestination").onkeydown=event=>{if(event.key==="Enter")searchGps();};
  say("modeLabel",localHardware?"LOCAL GPS / SENSOR / CV TEST":cameraOnly?"PHONE-ONLY GPS / CAMERA TEST":"GPS ROUTE TEST");say("destination","Enter a destination or say Sarathi, navigate to a place.");
  if(localHardware)say("unlock","Connect ESP32 and camera");
  if(cameraOnly){say("benchFooter","Camera-only experiment. No distance, floor or motor measurements. Use sighted supervision.");say("unlock","Start camera test");}
}

async function cameraGuide(v,epoch){
  if(!pose||performance.now()-orientationAt>500||Math.abs(pose.pitch-mountPitch)>8)return pathHold(indoorMode?"Waiting for fresh phone orientation.":"Waiting for fresh absolute phone orientation.");
  const goal=indoorMode?null:gpsNavigator.goal(Date.now());
  if(!indoorMode&&!goal)return pathHold("Waiting for a reliable GPS route.");
  const revision=permissionEpoch,steps=pathTracker.steps,stamp=now();
  const data={scan,at_ms:stamp,yaw_deg:pose.yaw,orientation_available:true};
  if(indoorMode){data.indoor_tracking=true;data.indoor_distance_m=indoorPlan.length;data.path_pose=pathTracker.snapshot(performance.now(),stamp);}
  else {
    data.gps_goal={...goal,at_ms:Math.round(goal.at_ms+offset)};
    if(gpsNavigator.detour){data.path_tracking=true;data.path_pose=pathTracker.snapshot(performance.now(),stamp);}
  }
  const result=await post("camera-guide",data);
  if(epoch!==photoEpoch||revision!==permissionEpoch||!navigating)return;
  if(!pose||Math.abs(headingDelta(pose.yaw,data.yaw_deg))>4||steps!==pathTracker.steps)return pathHold("Position changed. Checking a new view.");
  showCorridor(result,{cameraAt:v.at_ms,columns:[]},performance.now());
}

function drawIndoorMap(){
  if(!indoorMode)return;
  const canvas=$("indoorMap"),ctx=canvas.getContext("2d"),scale=canvas.width/6;
  ctx.fillStyle="#fff";ctx.fillRect(0,0,canvas.width,canvas.height);
  ctx.strokeStyle="#d2e2df";ctx.lineWidth=1;
  for(let i=0;i<=12;i++){const p=i*scale/2;ctx.beginPath();ctx.moveTo(p,0);ctx.lineTo(p,canvas.height);ctx.moveTo(0,p);ctx.lineTo(canvas.width,p);ctx.stroke();}
  const point=(p,color)=>{if(!p)return;ctx.fillStyle=color;ctx.beginPath();ctx.arc(p.x*scale,p.y*scale,7,0,Math.PI*2);ctx.fill();};
  if(indoorPlan.start&&indoorPlan.destination){ctx.strokeStyle="#006b5d";ctx.lineWidth=3;ctx.setLineDash([7,5]);ctx.beginPath();ctx.moveTo(indoorPlan.start.x*scale,indoorPlan.start.y*scale);ctx.lineTo(indoorPlan.destination.x*scale,indoorPlan.destination.y*scale);ctx.stroke();ctx.setLineDash([]);}
  point(indoorPlan.start,"#217346");point(indoorPlan.destination,"#c84a33");
  if(pathTracker.active)point(indoorPlan.position(pathTracker.x,pathTracker.y),"#2169ad");
  const describe=p=>p?`${p.x.toFixed(1)}, ${p.y.toFixed(1)} m`:"unset";
  say("indoorSelection",`Green start: ${describe(indoorPlan.start)} | Red destination: ${describe(indoorPlan.destination)} | Route ${indoorPlan.length.toFixed(1)} m. Blue is estimated position.`);
}
function selectIndoor(kind){
  if(navigating||indoorPaused||indoorRecording){speak("Stop the indoor route or finish recording before changing grid points.");return;}
  indoorSelect=kind;say("indoorStatus",`Tap the grid to mark the ${kind}.`);
  speak(`Tap the grid to mark the ${kind}.`);
}
function stopIndoor(){
  indoorRecording=false;indoorPaused=false;navigating=false;permissionEpoch++;pendingTurn=turnTarget=completedTurn=null;
  pathTracker.reset();indoorRemaining=null;lastPathPhase="";
  say("indoorStatus","Indoor route stopped.");hold("Indoor route stopped.");drawIndoorMap();
}
function pauseIndoor(){
  if(!navigating)return;
  indoorPaused=true;navigating=false;permissionEpoch++;pendingTurn=turnTarget=null;hold("Indoor guidance paused.");
  say("indoorStatus","Paused. Local movement tracking continues.");lastVoiceReport="Indoor guidance paused.";speak(lastVoiceReport);
}
function resumeIndoor(){
  if(!indoorPaused){speak("There is no paused indoor route.");return;}
  if(!pathTracker.snapshot(performance.now(),now()).valid||pathTracker.uncertainty>.8){say("indoorStatus","Tracking lost. Stop and return to the marked start.");speak("Tracking is lost. Stop and return to the marked start.");return;}
  indoorPaused=false;navigating=true;permissionEpoch++;lastPathPhase="";completedTurn=null;
  say("indoorStatus","Resumed. Rechecking camera evidence.");speak("Indoor guidance resumed.");
}
async function startIndoor(){
  if(indoorRecording){speak("Record the destination before starting navigation.");return;}
  if(indoorPaused){speak("Say Sarathi resume navigation, or stop the existing route first.");return;}
  if(navigating){speak("Indoor route already active.");return;}
  if(indoorPlan.length<.5||indoorPlan.length>9){say("indoorStatus","Select different start and destination points.");speak("Mark two different points on the grid.");return;}
  if(localHardware&&(!usb?.live||!hasStream||!baseline||!$("aligned").checked||latestFloor?.timing!=="device")){say("indoorStatus","Wait for schema 2 USB readings, floor calibration and alignment confirmation.");return;}
  if(!media||!analyzing){say("indoorStatus","Start the camera test first.");speak("Start the camera test first.");return;}
  try{
    if(typeof window.DeviceMotionEvent?.requestPermission==="function"&&await window.DeviceMotionEvent.requestPermission()!=="granted")throw Error("Motion permission required.");
  }catch(e){say("indoorStatus",e.message||"Motion permission unavailable.");return;}
  const time=performance.now();
  if(!pose||time-orientationAt>500||!pathTracker.start(pose.yaw,Number($("indoorStride").value),time)){say("indoorStatus","Fresh phone orientation and measured step length required.");return;}
  mountPitch=pose.pitch;permissionEpoch++;pendingTurn=turnTarget=completedTurn=null;lastPathPhase="";
  navigating=true;indoorRemaining=indoorPlan.length;scan=scanId();voice="speechSynthesis" in window;
  say("indoorStatus",`Indoor route started. ${indoorPlan.length.toFixed(1)} metres estimated.`);drawIndoorMap();
  speak("Indoor route started. Check the surroundings and wait for a fresh camera observation.");
}
if(indoorMode){
  $("indoorControls").hidden=false;
  $("indoorRecordStart").onclick=recordIndoorStart;$("indoorRecordDestination").onclick=recordIndoorDestination;
  $("indoorSetStart").onclick=()=>selectIndoor("start");$("indoorSetDestination").onclick=()=>selectIndoor("destination");
  $("indoorStart").onclick=startIndoor;$("indoorPause").onclick=()=>indoorPaused?resumeIndoor():pauseIndoor();$("indoorStop").onclick=()=>{stopIndoor();speak("Indoor route stopped.");};
  $("indoorMap").onclick=event=>{if(navigating||indoorPaused||indoorRecording)return;const box=event.currentTarget.getBoundingClientRect();if(indoorPlan.setPoint(indoorSelect,(event.clientX-box.left)*6/box.width,(event.clientY-box.top)*6/box.height)){if(indoorSelect==="start")indoorSelect="destination";drawIndoorMap();say("indoorStatus",indoorPlan.start&&indoorPlan.destination?"Stand at the green point, face the red point, then start indoor route.":"Tap the grid to mark the destination.");}};
  say("modeLabel",localHardware?"INDOOR SENSOR / CV TEST":"INDOOR CAMERA / LOCAL ROUTE TEST");say("unlock",localHardware?"Connect ESP32 and camera":"Start camera test");
  say("destination","Say Sarathi mark start here, mark destination here, start indoor navigation, status, pause, resume, or stop.");
  say("benchFooter",localHardware?"Indoor sensor and CV experiment. Keep motor disconnected. Use sighted supervision.":"Indoor camera-only experiment. Mark a real floor distance. Estimated position may drift. Use sighted supervision.");
  drawIndoorMap();
}

if(bleMode){
  say("unlock","Connect Bluetooth and camera");
  say("modeLabel",indoorMode?"INDOOR BLUETOOTH / SENSOR / CV TEST":"GPS BLUETOOTH / SENSOR / CV TEST");
  $("connect").hidden=true;$("init").hidden=true;
}

if(relayMode){
  say("unlock","Connect sensors and camera");
  say("modeLabel",indoorMode?"INDOOR LAPTOP RELAY / SENSOR / CV TEST":"GPS LAPTOP RELAY / SENSOR / CV TEST");
  say("accessHelp","Keep the ESP32 powered by USB and within Bluetooth range of the laptop. The laptop receives sensors and the phone provides camera and motion. Keep motor battery disconnected.");
  $("connect").hidden=true;$("init").hidden=true;$("usbProbe").hidden=true;
}

async function recordIndoorStart(){
  if(navigating||indoorPaused){speak("Stop navigation first.");return;}
  if(!media){say("recordStatus","Connect sensors and camera first.");return;}
  try{if(typeof window.DeviceMotionEvent?.requestPermission==="function"&&await window.DeviceMotionEvent.requestPermission()!=="granted")throw Error("Motion permission required.");}
  catch(e){say("recordStatus",e.message||"Motion permission unavailable.");return;}
  const t=performance.now();
  if(!pose||t-orientationAt>500||!pathTracker.start(pose.yaw,Number($("indoorStride").value),t)){say("recordStatus","Hold the phone upright and enter a measured step length.");return;}
  indoorPlan.start={x:3,y:5.75};indoorPlan.destination=null;mountPitch=pose.pitch;indoorRecording=true;drawIndoorMap();
  say("recordStatus","Start recorded. Walk to the destination, then record destination here.");speak("Start recorded. Walk to your destination and say Sarathi mark destination here.");
}
function recordIndoorDestination(){
  if(!indoorRecording){say("recordStatus","Record the start first.");speak("Record your start first.");return;}
  const current=pathTracker.snapshot(performance.now(),now());
  if(!current.valid||current.uncertainty_m>.8||!indoorPlan.recordWalk(current.x_m,current.y_m)){
    say("recordStatus","Reliable displacement unavailable. Return to the physical start and record again (0.5 to 5.5 metres)." );
    indoorRecording=false;pathTracker.reset();drawIndoorMap();speak("Recording incomplete. Return to the start and try again.");return;
  }
  indoorRecording=false;pathTracker.reset();drawIndoorMap();
  say("recordStatus",`Destination recorded: ${indoorPlan.length.toFixed(2)} m estimated from start. Return to the physical start, face destination, then start indoor route.`);
  speak(`Destination recorded, about ${indoorPlan.length.toFixed(1)} metres away. Return to your starting point and face the destination.`);
}
