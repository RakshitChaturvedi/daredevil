"use strict";

function parseCaneCommand(transcript){
  const text=transcript.toLowerCase().replace(/[.,!?’']/g," ").replace(/\s+/g," ").trim();
  const wake=/^(?:hey )?(?:sarathi|saarathi|sarati|sarthi|sarathy|sa rathi|sir athi)\s+/;
  const request=text.replace(wake,"").replace(/^(?:please )|(?: please)$/g,"");
  if(["stop","stop navigation","stop navigating","pause","pause navigation"].includes(request))return {kind:"stop"};
  if(["status","what do you see","what is ahead","what s ahead","report status"].includes(request))return {kind:"status"};
  if(["navigate","navigating","start","start navigating","start navigation","resume","resume navigation"].includes(request))return {kind:"navigate"};
  if(!wake.test(text)&&!/^navigate to /.test(request))return null;
  const target=/^(?:navigate|go|head) to (?:the )?([\p{L}][\p{L}\p{M}\p{N} -]{1,119})$/u.exec(request);
  return target?{kind:"navigate",target:target[1]}:null;
}

function chooseCaneCommand(alternatives) {
  const matches=Array.from(alternatives,alternative=>parseCaneCommand(alternative.transcript)).filter(Boolean);
  return matches.find(command=>command.kind==="stop")||matches[0]||null;
}

class CaneVoice {
  constructor(status, command, heard) {
    this.status=status;
    this.command=command;
    this.heard=heard;
    this.failures=0;
    this.restart=null;
    const Recognition=window.SpeechRecognition||window.webkitSpeechRecognition;
    if(!Recognition){status("Voice commands unavailable. Open Android Chrome.");return;}
    this.recognition=new Recognition();
    this.recognition.lang="en-IN";
    this.recognition.continuous=false;
    this.recognition.maxAlternatives=5;
    this.recognition.interimResults=false;
    this.recognition.onstart=()=>status("Listening. Say “Navigate,” “Status,” or “Stop.”");
    this.recognition.onresult=event=>{
      for(let i=event.resultIndex;i<event.results.length;i++){
        const result=event.results[i];
        if(!result.isFinal||this.speaking||!this.enabled)continue;
        this.failures=0;
        const command=chooseCaneCommand(result);
        this.heard(result[0].transcript,!!command);
        if(command){this.command(command);break;}
      }
    };
    this.recognition.onerror=event=>{
      if(event.error==="aborted")return;
      if(event.error==="no-speech"){
        status("No speech heard. Listening again shortly.");
        return;
      }
      if((event.error==="network"||event.error==="audio-capture")&&++this.failures<=3){
        status("Microphone interrupted. Retrying.");
        return;
      }
      this.enabled=false;
      status(["not-allowed","service-not-allowed"].includes(event.error)?"Microphone permission needed. Allow it in Android Chrome."
        :"Speech recognition unavailable: "+event.error+".");
    };
    this.recognition.onend=()=>{
      this.listening=false;
      this.scheduleListen(this.failures?1000*this.failures:200);
    };
  }
  listen(){
    if(!this.recognition||!this.enabled||this.speaking||this.listening)return;
    try {this.recognition.start();this.listening=true;}
    catch {
      if(++this.failures<=3)this.scheduleListen(700);
      else this.status("Unable to open microphone. Reopen the page in Android Chrome.");
    }
  }
  scheduleListen(delay){
    clearTimeout(this.restart);
    if(this.enabled&&!this.speaking)this.restart=setTimeout(()=>this.listen(),delay);
  }
  start(){this.enabled=true;this.failures=0;this.listen();}
  pauseForSpeech(){
    this.speaking=true;
    clearTimeout(this.restart);
    if(this.listening)this.recognition.abort();
  }
  resumeAfterSpeech(){this.speaking=false;this.scheduleListen(250);}
  stop(){
    this.enabled=false;
    clearTimeout(this.restart);
    if(this.listening)this.recognition.abort();
  }
}

if(typeof module!=="undefined")module.exports={parseCaneCommand,chooseCaneCommand};
