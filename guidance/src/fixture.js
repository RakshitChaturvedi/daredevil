"use strict";

const field=id=>document.getElementById(id);
const status=text=>{field("status").textContent=text;};
const controls=()=> {
  const enabled=port?.live&&field("ready").checked&&!pending&&!fault&&!document.hidden;
  field("fwd").disabled=field("rev").disabled=!enabled;
  field("cancel").disabled=!pending;
};
let port=null,pending=null,fault=false;
const key="sarathi-phone-access";
const fragment=new URLSearchParams(location.hash.slice(1)).get("access");
if(fragment)history.replaceState(null,"",location.pathname);
field("access").value=fragment||sessionStorage.getItem(key)||"";
field("access").hidden=!!field("access").value;

async function verify(token){
  const reply=await fetch("/api/status",{method:"POST",headers:{
    Authorization:"Bearer "+token,"X-Sarathi":"bench","Content-Type":"application/json"
  },body:"{}",signal:AbortSignal.timeout(3500)});
  if(!reply.ok)throw Error("Access expired or rejected. Reopen the private link.");
}

field("connect").onclick=async()=>{
  if(port?.live)return;
  field("connect").disabled=true;
  const token=field("access").value.trim();
  try {
    if(!token)throw Error("Enter your access token.");
    if(!navigator.usb)throw Error("Use Android Chrome with USB access.");
    const filter={vendorId:0x303a,productId:0x1001};
    const devices=await navigator.usb.getDevices();
    const board=devices.find(device=>device.vendorId===filter.vendorId&&device.productId===filter.productId)
      ||await navigator.usb.requestDevice({filters:[filter]});
    await verify(token);
    if(document.hidden)throw Error("Keep the fixture page visible.");
    port=new BenchUSB(()=>{},()=>{
      fault=true;
      pending=null;
      status("USB disconnected. Switch off the AA pack.");
      controls();
    });
    await port.connect(board);
    sessionStorage.setItem(key,token);
    field("connectPanel").hidden=true;
    field("pulsePanel").hidden=false;
    status("ESP32 connected. Each pulse requires a fresh fixture confirmation.");
  }catch(error){
    await port?.close();
    port=null;
    field("access").hidden=false;
    status(error.message);
  }finally{
    field("connect").disabled=false;
    controls();
  }
};

function announceStop(){
  return new Promise((resolve,reject)=>{
    if(!("speechSynthesis" in window)||speechSynthesis.speaking||speechSynthesis.pending){
      reject(Error("Speech is unavailable or busy. No pulse sent."));
      return;
    }
    const utterance=new SpeechSynthesisUtterance("Stop.");
    utterance.lang="en-IN";
    const timer=setTimeout(()=>reject(Error("Stop announcement timed out. No pulse sent.")),3500);
    utterance.onend=()=>{clearTimeout(timer);resolve();};
    utterance.onerror=()=>{clearTimeout(timer);reject(Error("Stop announcement failed. No pulse sent."));};
    speechSynthesis.speak(utterance);
  });
}

async function pulse(direction){
  if(pending||fault||!port?.live||!field("ready").checked||document.hidden)return;
  field("ready").checked=false;
  const ticket={cancelled:false};
  pending=ticket;
  controls();
  const allowed=()=>pending===ticket&&!ticket.cancelled&&port.live&&!document.hidden&&document.hasFocus();
  let requested=false;
  try {
    status("Saying Stop.");
    await announceStop();
    if(!allowed()){status("Cancelled. No pulse sent.");return;}
    status("Checking idle and requesting "+direction+".");
    requested=true;
    await port.fixturePulse(direction,allowed);
    status(direction+" command acknowledged. ESP32 confirmed idle. Record what moved.");
  }catch(error){
    fault ||= requested;
    status(error.message+(fault?" Switch off the AA pack before retrying.":""));
  }finally{
    pending=null;
    controls();
  }
}

function cancel(){
  if(pending)pending.cancelled=true;
  field("ready").checked=false;
  controls();
}
field("ready").onchange=controls;
field("fwd").onclick=()=>pulse("FWD");
field("rev").onclick=()=>pulse("REV");
field("cancel").onclick=cancel;
window.addEventListener("blur",cancel);
document.addEventListener("visibilitychange",()=>{if(document.hidden)cancel();else controls();});
window.addEventListener("pagehide",cancel);
