"use strict";

function parseCaneCommand(transcript){
  const text=transcript.toLowerCase().replace(/[.,!?]/g," ").replace(/\s+/g," ").trim();
  const match=/^(?:hey )?(?:sarathi|saarathi|sarati)\s+(.+)$/.exec(text);
  if(!match)return null;
  const request=match[1];
  if(["stop","stop navigation"].includes(request))return {kind:"stop"};
  if(["pause","pause navigation"].includes(request))return {kind:"pause"};
  if(["resume","resume navigation"].includes(request))return {kind:"resume"};
  if(["repeat","repeat that"].includes(request))return {kind:"repeat"};
  if(["mark start","set start","set starting point","mark starting point","mark start here","record start here","record start","set start here"].includes(request))return {kind:"mark_start"};
  if(["mark destination","set destination","mark end","set end point","mark destination here","record destination here","record destination","set destination here","mark end here"].includes(request))return {kind:"mark_destination"};
  if(["status","where am i","where am i right now","what do you see","what is ahead"].includes(request))return {kind:"status"};
  const choice=/^(?:choose |select )?option (one|two|three|[123])$/.exec(request);
  if(choice)return {kind:"choose",choice:({one:1,two:2,three:3})[choice[1]]||Number(choice[1])};
  if(["navigate","start navigation","start indoor navigation","start indoor route","navigate indoors"].includes(request))return {kind:"navigate"};
  const target=/^(?:navigate|go|head) to (?:the )?([\p{L}\p{N}][\p{L}\p{N} '-]{1,198})$/u.exec(request);
  return target?{kind:"navigate",target:target[1]}:null;
}

class CaneVoice {
  constructor(status, command) {
    this.status=status;
    this.command=command;
    const Recognition=window.SpeechRecognition||window.webkitSpeechRecognition;
    if(!Recognition){status("Voice commands unavailable. Open Android Chrome.");return;}
    this.recognition=new Recognition();
    this.recognition.lang="en-IN";
    this.recognition.continuous=true;
    this.recognition.interimResults=false;
    this.recognition.onstart=()=>status("Listening for “Sarathi”.");
    this.recognition.onresult=event=>{
      for(let i=event.resultIndex;i<event.results.length;i++){
        const result=event.results[i];
        if(!result.isFinal||this.speaking||!this.enabled)continue;
        const heard=parseCaneCommand(result[0].transcript);
        if(heard){this.command(heard);break;}
      }
    };
    this.recognition.onerror=event=>{
      if(event.error==="aborted"||event.error==="no-speech")return;
      this.enabled=false;
      status(event.error==="not-allowed"?"Microphone permission needed. Allow it in Android Chrome."
        :"Speech recognition unavailable: "+event.error+".");
    };
    this.recognition.onend=()=>{
      this.listening=false;
      if(this.enabled&&!this.speaking)setTimeout(()=>this.listen(),350);
    };
  }
  listen(){
    if(!this.recognition||!this.enabled||this.speaking||this.listening)return;
    try {this.recognition.start();this.listening=true;}
    catch {this.status("Unable to open microphone. Reopen the page in Android Chrome.");}
  }
  start(){this.enabled=true;this.listen();}
  pauseForSpeech(){
    this.speaking=true;
    if(this.listening)this.recognition.abort();
  }
  resumeAfterSpeech(){this.speaking=false;this.listen();}
  stop(){
    this.enabled=false;
    if(this.listening)this.recognition.abort();
  }
}

if(typeof module!=="undefined")module.exports={parseCaneCommand};
