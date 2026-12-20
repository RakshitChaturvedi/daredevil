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
const fixtureMode=location.pathname==="/fixture/steer"||(location.protocol!=="https:"&&mode==="motor-stand");
const voiceMode=!fixtureMode&&(location.protocol==="https:"||mode==="voice");
const corridorMode=fixtureMode||voiceMode||mode!=="bench";
let decisionTrace=null,intendedHeading=null;
function setIntendedHeading(){
  if(!pose||performance.now()-poseReceivedAt>=600){
    say("headingStatus","Waiting for current phone orientation.");
    return;
  }
  intendedHeading=pose.yaw;
  permissionEpoch++;
  turnTarget=null;
  completedTurn=null;
  showTurn(null);
  hold("Checking the new intended heading.");
  say("headingStatus","Using the current heading.");
}
$("setHeading").onclick=setIntendedHeading;
$("recordDecisions").onclick=()=>{
  if(decisionTrace!==null){
    const url=URL.createObjectURL(new Blob(
      [JSON.stringify({schema:1,frames:decisionTrace})],{type:"application/json"}));
    const link=document.createElement("a");
    link.href=url;
    link.download="sarathi-decisions.json";
    link.click();
    setTimeout(()=>URL.revokeObjectURL(url),1000);
    decisionTrace=null;
    say("recordDecisions","Record decisions");
    return;
  }
  decisionTrace=[];
  say("recordDecisions","Save decision trace");
};
let backend="",local=false,access="",offset=0,scan="",run=0;
let usb=null,decoder,media=null,latestFloor=null,frontAt=0,latestGrid=null,baseline=null,samples=null;
let hasStream=false,lastImage=0,lastFrame=0,analyzing=false,reference=false,photo=null;
let activeLane=null;
let until=0,permissionEpoch=0,photoEpoch=0,usbBusy=false;
let voice=false,lastSpoken=0,lastTurn=0,scanUntil=0;
let autoMode=false,starting=false;
let pose=null,framePose=null,mountPitch=null,turnTarget=null;
let poseReceivedAt=-Infinity;
let movedAt=0,lastCueAt=0;
let pendingTurn=null,stopSpeaking=false,stopSpokenAt=-Infinity;
let completedTurn=null;
let fixtureArm=null,fixtureBusy=false,fixtureFault=false,fixtureDepth=null,fixtureCandidate=null;
const fixtureLimits={milliseconds:6500, pulses:3, settleMs:240, tolerance:3, minProgress:1.5};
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
  opening_ahead:"Opening detected ahead.",
  depth_unknown:"The intended path is uncertain.",
  confirming:"Checking the opening against a second camera frame.",
  route_needs_rescan:"The intended heading is outside the observed lanes. Recheck in place."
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
      signal:AbortSignal.timeout(4200),cache:"no-store"});
  if(!r.ok)throw Error(r.status===401?"Check your bench access token.":"Bench unavailable ("+r.status+").");
  return r.json();
}
function hold(reason){
  until=0;
  activeLane=null;
  say("action","Hold");
  say("reason",reason);
  if(corridorMode)say("motorPreview","Motor preview: idle.");
}
function releaseFixture(message="Motor idle."){
  fixtureArm=null;
  fixtureCandidate=null;
  if(fixtureMode){
    say("fixtureEnable","Start measured turn");
    if(!fixtureBusy&&!fixtureFault)say("fixtureStatus",message);
  }
}
function armFixture(){
  if(!fixtureMode||fixtureBusy||fixtureFault||fixtureArm||document.hidden)return;
  const waiting=!$("fixtureReady").checked?"Confirm the supported fixture and reachable cutoff."
    :!usb?.live?"Connect the ESP32 over USB."
    :!analyzing?"Camera analysis needs to be running."
    :!pose||performance.now()-poseReceivedAt>=600?"Point the rear camera across the room and check phone orientation."
    :!baseline?"Waiting for a stable flat-floor baseline.":null;
  if(waiting){say("fixtureStatus",waiting+" Motor idle.");return;}
  $("fixtureReady").checked=false;
  const ticket={spokenAt:null,until:performance.now()+fixtureLimits.milliseconds,
    pulses:0, goal:null, requireAfter:0, waitReason:"No new steering decision."};
  fixtureArm=ticket;
  say("fixtureEnable","Cancel turn");
  setTimeout(()=>{
    if(fixtureArm===ticket){
      const message=ticket.pulses?"Turn timed out before the target.":"No pulse sent. "+ticket.waitReason;
      releaseFixture(message);
    }
  },fixtureLimits.milliseconds);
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
  if(!ticket||ticket.spokenAt===null||sent<Math.max(ticket.spokenAt,ticket.requireAfter)
      ||fixtureBusy||fixtureFault||!port?.live||!pose||ticket.pulses>=fixtureLimits.pulses)return;
  if(ticket.goal&&ticket.goal.direction!==preview){
    releaseFixture("The observed opening changed. Turn ended before target.");
    return;
  }
  const goal=ticket.goal||{direction:preview, degrees:candidate.turn_deg, startYaw:pose.yaw};
  const progress=()=>Math.sign(goal.degrees)*headingDelta(pose.yaw,goal.startYaw);
  const range=Math.abs(goal.degrees);
  fixtureCandidate=candidate;
  const allowed=()=>fixtureArm===ticket&&fixtureCandidate===candidate&&usb===port&&port.live&&analyzing&&!document.hidden
    &&now()<candidate.expires_ms&&performance.now()<ticket.until&&pose
    &&performance.now()-poseReceivedAt<600
    &&progress()>=-fixtureLimits.tolerance&&progress()<range-fixtureLimits.tolerance
    &&mountPitch!==null&&Math.abs(pose.pitch-mountPitch)<=8
    &&fixtureDepth?.[candidate.turn_deg<0?"left":"right"]===true
    &&photo&&!photo.problem&&now()-photo.at_ms<1200
    &&photo.at_ms===candidate.camera_at_ms
    &&latestFloor?.row.timeout===false&&valid(latestFloor.row.raw_mm)&&baseline
    &&Math.abs(latestFloor.row.raw_mm-baseline)<150;
  if(!allowed()){
    ticket.waitReason="The candidate expired or the latest sensor and camera checks did not agree.";
    say("fixtureStatus",ticket.waitReason);
    return;
  }
  ticket.goal=goal;
  ticket.pulses++;
  const progressBefore=progress();
  fixtureBusy=true;
  let endMessage=null,complete=false;
  try {
    say("fixtureStatus","Turning "+(goal.degrees<0?"left":"right")+" toward "+range+"°. Pulse "+ticket.pulses+".");
    await port.fixturePulse(preview,allowed);
    const idleAt=performance.now();
    await new Promise(resolve=>setTimeout(resolve,fixtureLimits.settleMs));
    if(fixtureArm!==ticket){
      endMessage="Turn ended. ESP32 confirmed idle.";
    }else if(!pose||poseReceivedAt<idleAt||Math.abs(pose.pitch-mountPitch)>8){
      endMessage="ESP32 confirmed idle. Could not verify orientation after the pulse.";
    }else if(Math.abs(progress()-range)<=fixtureLimits.tolerance){
      complete=true;
      endMessage="Turn complete. Measured "+Math.round(progress())+"°. ESP32 confirmed idle.";
    }else if(progress()>range+fixtureLimits.tolerance){
      endMessage="ESP32 confirmed idle. The turn passed its target.";
    }else if(progress()-progressBefore<fixtureLimits.minProgress){
      endMessage="ESP32 confirmed idle. The phone did not measure enough motion in the requested direction.";
    }else if(ticket.pulses>=fixtureLimits.pulses){
      endMessage="ESP32 confirmed idle. Pulse limit reached before the target.";
    }else{
      ticket.requireAfter=performance.now();
      ticket.waitReason="Waiting for fresh readings for the remaining angle.";
      say("fixtureStatus","Measured "+Math.round(progress())+"° of "+range+"°. "+ticket.waitReason);
    }
  }catch(error){
    fixtureFault=true;
    say("fixtureStatus",error.message+" Switch the AA pack off.");
  }finally{
    fixtureBusy=false;
    fixtureCandidate=null;
    if(fixtureFault)releaseFixture();
    else if(endMessage){
      releaseFixture(endMessage);
      if(complete)speak("Turn complete.");
    }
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
  if(!mayCueAfterTurn(completedTurn,turn,evidence)){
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
function showCorridor(result,evidence,sent){
  const context=result.corridor_context;
  const cause=result.reason==="route_needs_rescan"?result.reason:context?.cause;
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
      if(fixtureArm&&fixtureArm.spokenAt!==null&&!fixtureBusy){
        fixtureArm.waitReason=explanation;
        say("fixtureStatus","Waiting. "+explanation);
      }
    }
    clearCorridorAt=0;
    if(!fixtureMode&&result.scan_expires_ms>now()){
      hold(explanation+range+" No opening verified. Check a side in place.");
      showTurn(result.scan_turn_deg,result.scan_expires_ms,evidence,cause);
      return;
    }
    showTurn(null);
    hold(explanation+range);
    if(!fixtureMode&&corridorHazards.has(cause)&&cause!==lastCorridorHazard&&!turnTarget&&!stopSpeaking){
      announceStop("Stop. "+explanation,cause);
    }
    return;
  }
  until=candidate.expires_ms;
  activeLane=result.corridor_evidence?.selected_lane??null;
  const turn=candidate.turn_deg;
  if(turn===0&&cause==="opening_ahead"){
    if(!clearCorridorAt)clearCorridorAt=performance.now();
    if(performance.now()-clearCorridorAt>=1500)lastCorridorHazard="";
  }else clearCorridorAt=0;
  if(!fixtureMode)showTurn(turn,candidate.expires_ms,evidence,cause);
  const preview=candidate.motor_preview;
  const previewMatches=turn<0?preview==="FWD":turn>0&&preview==="REV";
  if(fixtureCandidate?.motor_preview!==preview)fixtureCandidate=null;
  if(fixtureArm&&!fixtureBusy&&turn===0)fixtureArm.waitReason="The engine saw an opening ahead and requested no turn.";
  if(previewMatches&&mayCueAfterTurn(completedTurn,turn,evidence)){
    say("motorPreview","Steering decision: "+preview+" · "+(turn<0?"left":"right")+".");
    if(fixtureMode)applyFixtureDecision({...candidate,camera_at_ms:result.camera_at_ms},preview,sent);
  }else say("motorPreview","Motor preview: idle.");
  say("action",turn?(turn<0?"Inspect left":"Inspect right"):"Opening detected ahead");
  say("reason",explanation+range+" Observation only.");
}
function onOrientation(event){
  const next=cameraOrientation(event);
  if(!next){
    if(pose)permissionEpoch++;
    pose=null;
    say("orientation","Keep the rear camera pointed across the room.");
    return;
  }
  if(pose&&Math.abs(headingDelta(next.yaw,pose.yaw))>=3)movedAt=performance.now();
  pose=next;
  poseReceivedAt=performance.now();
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
    tile.textContent=blocked?(blocked[i]?"Region":"No region"):"Unknown";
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
    say("privacy",local?"Send snapshots to the laptop for this stationary test.":"Send camera frames to AWS Rekognition for billable analysis.");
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
  if(v.problem||(!corridorMode&&v.blocked.some(Boolean))){
    if(!prior||prior.problem!==v.problem||prior.blocked.some((item,i)=>item!==v.blocked[i]))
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
    if(learn)reference=v.problem==="reference_saved";
    if(v.problem==="scene_changed"||v.problem==="need_reference"){
      reference=false;pause();say("detection","Scene changed substantially. Set a new empty view.");
    }
    say("visionState",analyzing?"Analyzing":"Preview");
  }catch(e){
    if(epoch!==photoEpoch)return;
    pause();say("detection",e.message);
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

function laneStillOpen(lane){
  return Number.isInteger(lane)&&latestGrid?.every((value,i)=>{
    const column=3-i%4;
    if(column===lane||column===lane+1)return valid(value)&&value>=1500;
    return !valid(value)||value>=350;
  });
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
  frontAt=part.now;latestGrid=row.raw_mm;grid(latestGrid);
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
  const keepCue=corridorMode&&until>now()&&laneStillOpen(activeLane);
  if(!baseline)hold("Measure a stable floor baseline.");
  else if(!$("aligned").checked)hold("Check the camera and grid alignment.");
  else if(!keepCue&&!row.raw_mm.every(valid))hold("Incomplete depth grid. Checking candidate lanes.");
  else if(!keepCue)hold("Waiting for a paired decision.");
  // Let AWS evaluate each available sensor pair independently of camera inference.
  // The guide still withholds directions when the camera is unavailable or invalid.
  if(!analyzing||!floor||floor.timing!==timing||part.now-floor.now>150||usbBusy)return;
  const revision=++permissionEpoch;
  const currentPose=performance.now()-poseReceivedAt<600?pose:null;
  const level=currentPose&&mountPitch!==null?Math.abs(currentPose.pitch-mountPitch)<=8:mountPitch===null;
  const recording=decisionTrace;
  const sample={scan,at_ms:floor.now,timing,front:row,floor:floor.row,
    yaw_deg:pose?.yaw??0,aligned:$("aligned").checked&&level,baseline_mm:baseline,
    mode:corridorMode?"corridor":"bench",orientation_available:!!currentPose,
    intended_heading_deg:intendedHeading,trace:recording!==null};
  const sent=performance.now();
  usbBusy=true;
  post("guide",sample).then(result=>{
    if(recording&&recording===decisionTrace&&result.trace){
      const {trace,...cue}=result;
      if(recording.length>=300)recording.shift();
      recording.push({...trace,cue});
    }
    if(revision!==permissionEpoch)return;
    if((corridorMode&&(!pose||performance.now()-poseReceivedAt>=600))
        ||(pose&&Math.abs(headingDelta(pose.yaw,sample.yaw_deg))>4)){
      showTurn(null);
      return hold("Checking the new direction.");
    }
    say("timing","Grid "+(gap?(1000/gap).toFixed(1)+" Hz":"live")+" · Decision "+Math.round(performance.now()-sent)+" ms");
    const columns=Array.from({length:4},(_,i)=>{
      const ranges=row.raw_mm.filter((range,j)=>j%4===3-i&&valid(range));
      return ranges.length?Math.min(...ranges):null;
    });
    const evidence=Number.isFinite(result.camera_at_ms)?{cameraAt:result.camera_at_ms,columns}:null;
    if(corridorMode){
      if(result.corridor&&!laneStillOpen(result.corridor_evidence?.selected_lane)){
        showTurn(null);
        return hold("Forward ranges changed. Checking the opening again.");
      }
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
  }).catch(()=>{if(revision===permissionEpoch)hold("Connection lost.");}).finally(()=>{usbBusy=false;});
}
async function connectUSB(device){
  const epoch=run, port=new BenchUSB(line=>{if(epoch===run)lineReceived(line);},()=>{
    if(epoch===run){stop();say("usbInfo","USB disconnected. Reconnect the ESP32.");}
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
  const port=usb;usb=null;port?.close();
  if(media)media.getTracks().forEach(t=>t.stop());
  video.srcObject=null;media=null;
  hasStream=false;reference=false;lastFrame=lastImage=frontAt=0;
  latestFloor=latestGrid=samples=baseline=null;
  pose=framePose=null;mountPitch=null;lastCueAt=lastSpoken=0;lastTurn=0;
  poseReceivedAt=-Infinity;
  intendedHeading=null;
  say("headingStatus","");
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
async function connectCloud(fromTap){
  if(starting||document.hidden)return;
  const token=$("token").value.trim()||sessionStorage.getItem(phoneAccessKey)||"";
  if(!token){$("gate").hidden=false;return;}
  starting=true;
  $("unlock").disabled=true;
  try{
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
    if(voiceMode){
      $("token").hidden=true;
      // Voice status remains available while Chrome is still setting up sensors.
      voiceControl.start();
    }
    if(!navigator.usb)throw Error("Open this page in Android Chrome to connect the ESP32.");
    const devices=await navigator.usb.getDevices();
    let device=devices.find(item=>item.vendorId===usbFilter.vendorId&&item.productId===usbFilter.productId);
    if(!device&&fromTap)device=await navigator.usb.requestDevice({filters:[usbFilter]});
    if(!device)throw Error("Tap Connect to grant access to the USB ESP32.");
    $("consent").checked=true;
    $("off").checked=true;
    $("aligned").checked=true;
    voice="speechSynthesis" in window;
    if(!usb?.live){
      const saved=fixtureMode?0:Number(sessionStorage.getItem(floorKey));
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
        if(usb!==port||!port?.live||hasStream)return;
        try{await port.initialize(()=>usb===port&&!hasStream&&!document.hidden);}
        catch(e){if(usb===port)say("usbInfo",e.message);}
      },1200);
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
    say("note",e.message||"Tap Connect to retry.");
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
  if(until&&t>=until)hold("Waiting for fresh readings.");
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
  say("benchFooter","Corridor observations only. Motor control disabled.");
  say("accessHelp","Allow Android Chrome to use the camera, microphone, and ESP32. Camera frames go to AWS. Speech recognition may use Chrome’s online speech service.");
  for(const section of document.querySelectorAll(".diagnostics"))section.setAttribute("inert","");
  voiceControl=new CaneVoice(message=>{
    say("listening",message);
    if(message.startsWith("Microphone permission needed")){
      $("gate").hidden=false;
      say("note",message);
    }
  },command=>{
    if(command.kind==="stop"){
      navigating=false;
      pendingTurn=turnTarget=null;
      permissionEpoch++;
      hold("Voice navigation paused.");
      speak("Navigation paused.");
      return;
    }
    if(command.kind==="status"){
      speak(lastVoiceReport);
      return;
    }
    if(!navigating) setIntendedHeading();
    navigating=true;
    completedTurn=null;
    lastCorridorHazard="";
    say("destination",command.target?"Requested destination: "+command.target+". Landmark tracking unavailable.":"Navigation started.");
    speak(command.target?"Navigation started. I heard "+command.target+". I can report nearby openings and obstacles, but I cannot locate that destination yet.":"Navigation started.");
  },(transcript,matched)=>{
    $("heard").hidden=false;
    say("heard","Heard: “"+transcript.slice(0,90)+"”"+(matched?"":". Try “Navigate,” “Status,” or “Stop.”"));
  });
}
if(fixtureMode){
  $("motorFixture").hidden=false;
  say("modeLabel","FLOOR FIXTURE • ASSISTED STEERING");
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
if(autoMode){
  if(sharedAccess||sessionStorage.getItem(phoneAccessKey)){
    $("gate").hidden=true;
    connectCloud(false);
  }else $("gate").hidden=false;
}else{
  $("accessHelp").hidden=true;
  unlock();
}
