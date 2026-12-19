"use strict";
const $=id=>document.getElementById(id);
const say=(id,v)=>{$(id).textContent=v;};
const frame=$("frame"), pen=frame.getContext("2d"), video=$("video");
const raw=document.createElement("canvas");
raw.width=frame.width;raw.height=frame.height;
const ctx=raw.getContext("2d");
const scanId=()=>crypto.randomUUID().replaceAll("-","");
const valid=v=>Number.isInteger(v)&&v>0&&v<=4000;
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
  say("action","Hold");
  say("reason",reason);
}
function speak(text,onEnd,onFailure){
  if(!voice||speechSynthesis.speaking||speechSynthesis.pending)return false;
  const message=new SpeechSynthesisUtterance(text);
  message.lang="en-IN";
  message.onend=onEnd;
  message.onerror=event=>{
    onFailure?.();
    if(autoMode&&event.error==="not-allowed"){
      $("gate").hidden=false;
      say("note","Tap Connect once to allow voice on this page.");
    }
  };
  speechSynthesis.speak(message);
  return true;
}
function showTurn(turn,expires=0,evidence=null){
  if(turnTarget)return;
  if((turn!==-15&&turn!==15)||expires<=now()){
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
  pendingTurn={degrees:turn,expires,yaw:pose?.yaw,evidence};
  scanUntil=performance.now()+Math.max(0,expires-now());
  speakPendingTurn();
}
function speakPendingTurn(){
  if(!pendingTurn||pendingTurn.expires<=now()||turnTarget||stopSpeaking)return;
  const time=performance.now();
  const {degrees, yaw, evidence}=pendingTurn;
  if(time-movedAt<300||lastSpoken&&time-lastSpoken<950)return;
  if(pose&&(yaw===undefined||Math.abs(headingDelta(pose.yaw,yaw))>4))return;
  if(pose?time-lastCueAt<1800:degrees===lastTurn)return;
  const cue=Math.abs(degrees)+" degrees "+(degrees<0?"left":"right");
  if(!voice){
    say("scanCue","Stop. "+cue);
    return;
  }
  if(time-stopSpokenAt>2000){
    const epoch=photoEpoch;
    stopSpeaking=speak("Stop.",()=>{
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
    if(stopSpeaking)say("scanCue","Stop");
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
  if(!analyzing||!floor||floor.timing!==timing||part.now-floor.now>150||usbBusy)return;
  const revision=++permissionEpoch;
  const level=pose&&mountPitch!==null?Math.abs(pose.pitch-mountPitch)<=8:mountPitch===null;
  const sample={scan,at_ms:floor.now,timing,front:row,floor:floor.row,
    yaw_deg:pose?.yaw??0,aligned:$("aligned").checked&&level,baseline_mm:baseline};
  const sent=performance.now();
  usbBusy=true;
  post("guide",sample).then(result=>{
    if(revision!==permissionEpoch)return;
    if(pose&&Math.abs(headingDelta(pose.yaw,sample.yaw_deg))>4){
      showTurn(null);
      return hold("Checking the new direction.");
    }
    say("timing","Grid "+(gap?(1000/gap).toFixed(1)+" Hz":"live")+" · AWS decision "+Math.round(performance.now()-sent)+" ms");
    const columns=Array.from({length:4},(_,i)=>{
      const ranges=row.raw_mm.filter((range,j)=>j%4===3-i&&valid(range));
      return ranges.length?Math.min(...ranges):null;
    });
    const evidence=Number.isFinite(result.camera_at_ms)?{cameraAt:result.camera_at_ms,columns}:null;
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
  const port=usb;usb=null;port?.close();
  if(media)media.getTracks().forEach(t=>t.stop());
  video.srcObject=null;media=null;
  hasStream=false;reference=false;lastFrame=lastImage=frontAt=0;
  latestFloor=samples=baseline=null;
  pose=framePose=null;mountPitch=null;lastCueAt=lastSpoken=0;lastTurn=0;
  completedTurn=null;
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
      const saved=Number(sessionStorage.getItem(floorKey));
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
if(autoMode){
  $("gate").hidden=false;
  if(!sharedAccess&&sessionStorage.getItem(phoneAccessKey))connectCloud(false);
}else{
  $("accessHelp").hidden=true;
  unlock();
}
