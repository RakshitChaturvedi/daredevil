"use strict";

const element=id=>document.getElementById(id);
const set=(id,value)=>{element(id).textContent=value;};
let route=null, index=-1, epoch=0, pending=null, useSpeech=false, lastPose=null;
let voiceEnabled=false;
const parameters=new URLSearchParams(location.search);
const side=parameters.get("side")==="left"?"left":"right";
const fragment=new URLSearchParams(location.hash.slice(1));
const accessKey="sarathi-phone-access";
const linkAccess=fragment.get("access");
const access=linkAccess||window.sessionStorage?.getItem(accessKey);
if(linkAccess){
  window.sessionStorage.setItem(accessKey,linkAccess);
  history.replaceState(null,"",location.pathname+location.search);
}
element("review").hidden=parameters.get("model")!=="1";
element("mapOption").hidden=parameters.get("maps")!=="1";
const voice=new CaneVoice(status=>set("listening",status),command=>dispatch(command),()=>{});

function say(words){
  set("cue",words);
  if(!useSpeech||!window.speechSynthesis) return;
  const utterance=new SpeechSynthesisUtterance(words);
  utterance.lang="en-IN";
  voice.pauseForSpeech();
  utterance.onend=utterance.onerror=()=>voice.resumeAfterSpeech();
  speechSynthesis.cancel();
  speechSynthesis.speak(utterance);
}

function stop(words){
  epoch++;
  route=pending=null;
  index=-1;
  window.speechSynthesis?.cancel();
  set("phase","Stopped");
  set("turn","Motor simulation idle");
  set("heading","");
  element("sample").hidden=element("sense").hidden=true;
  element("advance").disabled=true;
  say(words);
}

async function start(destination){
  const run=++epoch;
  route=pending=null;
  index=-1;
  set("phase","Scanning at the starting position");
  element("advance").disabled=true;
  element("sample").hidden=element("sense").hidden=true;
  set("turn","Motor simulation idle");
  set("heading","");
  say("Simulating a stationary 360 degree scan.");
  try {
    const headers={"Content-Type":"application/json","X-Sarathi":"bench"};
    if(access) headers.Authorization="Bearer "+access;
    const useMap=!element("mapOption").hidden&&element("useMap").checked;
    const payload={side};
    if(useMap){
      if(!destination) throw Error("Say Navigate to followed by the full campus destination.");
      if(!navigator.geolocation) throw Error("GPS is unavailable in this browser.");
      const fix=await new Promise((resolve,reject)=>navigator.geolocation.getCurrentPosition(
        resolve,()=>reject(Error("Could not get a current GPS fix.")),
        {enableHighAccuracy:true,maximumAge:0,timeout:10000}));
      if(run!==epoch) return;
      Object.assign(payload,{use_map:true,destination,lat:fix.coords.latitude,
        lng:fix.coords.longitude,accuracy:fix.coords.accuracy,timestamp:fix.timestamp/1000});
    }
    const response=await fetch("/api/rehearsal",{method:"POST",headers,
      body:JSON.stringify(payload),signal:AbortSignal.timeout(useMap?20000:3500)});
    if(response.status===401) throw Error("Open the Sarathi phone page with your access link first.");
    const result=await response.json();
    if(!response.ok||!result.steps) throw Error([result.status,...(result.choices||[])].filter(Boolean).join(". ")
      ||"Could not load the rehearsal.");
    if(run!==epoch) return;
    route=result;
    set("phase","Scan complete");
    element("evidence").hidden=false;
    const openings=route.scan.filter(view=>view.state==="open").map(view=>view.bearing_deg+"°");
    const source=route.map?"Amazon Location: "+route.map.destination+" · "+route.map.distance_m+
      " m. "+route.map.first_instruction+". ":"";
    set("scan",source+route.scan.length+" simulated headings sampled. Openings at "+
      openings.map(angle=>Math.round(parseFloat(angle))+"°").join(" and ")+".");
    say(route.map?"Map route loaded. Rehearsing its first direction with simulated sensor input."
      :"Selected the opening that matches the simulated route to "+(destination||"the library")+".");
    element("advance").disabled=false;
  }catch(error){
    if(run===epoch) stop(error.message);
  }
}

function dispatch(command){
  if(command?.kind==="stop") return stop("Rehearsal stopped.");
  if(command?.kind==="status") return say(element("cue").textContent);
  if(command?.kind==="navigate") return start(command.target);
  say("Say Navigate to the library or use the Run route button.");
}

function beginTurn(degrees, simulatedMotor){
  pending={degrees, simulatedMotor, measured:0, start:null};
  element("advance").disabled=true;
  element("sample").hidden=element("sense").hidden=false;
  const direction=degrees<0?"left":"right";
  set("turn",simulatedMotor?"Expected polarity "+(degrees<0?"FWD":"REV"):"Hand turn in simulation");
  say("Stop. "+(simulatedMotor?"Simulated turn ":"Reorient by hand ")+direction+" "+Math.abs(degrees)+" degrees.");
}

function measure(change){
  if(!pending) return;
  const progress=Math.sign(pending.degrees)*change;
  const remaining=Math.abs(pending.degrees)-progress;
  set("heading","Measured "+Math.round(change)+"°");
  if(progress < -3 || remaining < -3){
    pending=null;
    element("sample").hidden=element("sense").hidden=true;
    set("turn","Motor simulation stopped");
    say("Turn verification failed. Restart the rehearsal.");
    return;
  }
  if(Math.abs(remaining)>3) return;
  const simulatedMotor=pending.simulatedMotor;
  pending=null;
  element("sample").hidden=element("sense").hidden=true;
  set("turn",simulatedMotor?"Expected STOP · motor simulation idle":"Heading confirmed");
  element("advance").disabled=false;
  say("Turn matched. Simulated travel can resume.");
}

function advance(){
  if(!route||pending) return;
  index++;
  const step=route.steps[index];
  if(!step){
    set("phase",route.map?"Map-assisted rehearsal complete":"Destination reached in simulation");
    say("Simulated route complete.");
    element("advance").disabled=true;
    return;
  }
  set("phase",step.name);
  set("floor","Downward range "+step.floor_mm+" mm. Flat-floor baseline "+step.baseline_mm+" mm.");
  set("decision",step.cue.reason.replaceAll("_"," ")+
    (step.camera.length?" · Camera region: "+step.camera[0].name:""));
  element("ranges").replaceChildren(...step.grid_mm.map(value=>{
    const cell=document.createElement("span");
    cell.className=value<1500?"near":"";
    cell.textContent=Math.round(value/10);
    return cell;
  }));
  const candidate=step.cue.corridor;
  if(candidate?.turn_deg) return beginTurn(candidate.turn_deg,true);
  const previous=route.steps[index-1];
  const previousHeading=previous?.cue.corridor?.bearing_deg??previous?.yaw_deg;
  const mapTurn=Number.isFinite(previousHeading)?Math.round(headingDelta(step.yaw_deg,previousHeading)):0;
  if(mapTurn) return beginTurn(mapTurn,false);
  set("turn","Motor simulation idle");
  if(!candidate){
    say("Stop. "+(step.cue.reason==="possible_drop"?"Possible drop.":"No current opening."));
    set("advance","Recheck in simulation");
  }else{
    say("Walk straight in the simulation.");
    set("advance","Next route segment");
  }
}

element("start").onclick=()=>dispatch(parseCaneCommand(element("command").value));
element("command").onkeydown=event=>{if(event.key==="Enter")element("start").click();};
element("stop").onclick=()=>stop("Rehearsal stopped.");
element("advance").onclick=advance;
element("voice").onclick=()=>{
  useSpeech=voiceEnabled=!voiceEnabled;
  if(voiceEnabled) voice.start(); else voice.stop();
  set("voice",voiceEnabled?"Disable speech":"Enable speech");
};
element("sample").onclick=()=>{
  if(!pending) return;
  pending.start=null;
  pending.measured+=Math.sign(pending.degrees)*Math.min(5,Math.abs(pending.degrees-pending.measured));
  measure(pending.measured);
};
element("sense").onclick=async()=>{
  const turn=pending;
  if(!turn) return;
  try{
    if(typeof window.DeviceOrientationEvent?.requestPermission==="function"
        &&await window.DeviceOrientationEvent.requestPermission()!=="granted") throw Error();
    if(turn!==pending) return;
    pending.start=lastPose&&performance.now()-lastPose.at<500?lastPose.yaw:null;
    pending.measurePhone=true;
    set("heading","Hold the handle still briefly, then turn it by hand.");
  }catch{
    set("heading","Phone orientation unavailable. Use simulated heading readings.");
  }
};
element("review").onclick=async()=>{
  element("review").disabled=true;
  set("modelReview","Reviewing the synthetic chair image and its matching ranges.");
  try{
    const response=await fetch("/api/rehearsal-review",{method:"POST",
      headers:{"Content-Type":"application/json","X-Sarathi":"bench"},
      body:JSON.stringify({side}),signal:AbortSignal.timeout(25000)});
    if(response.status===403) throw Error("Enable the local server's model review option first.");
    if(!response.ok) throw Error("The configured vision model could not complete the review.");
    const review=await response.json();
    const lane=review.lane===null?"abstained":["left","centre","right"][review.lane];
    set("modelReview",review.status==="reviewed"
      ?"Model review: "+lane+". "+review.observation:"Model review unavailable for this observation.");
  }catch(error){
    set("modelReview",error.message);
  }finally{
    element("review").disabled=false;
  }
};
window.addEventListener("deviceorientation",event=>{
  const pose=cameraOrientation(event);
  if(!pose) return;
  lastPose={...pose,at:performance.now()};
  if(!pending?.measurePhone) return;
  if(pending.start===null) pending.start=pose.yaw;
  measure(headingDelta(pose.yaw,pending.start));
});
window.addEventListener("pagehide",()=>stop("Rehearsal stopped."));
