"use strict";
// ESP32-S3 USB Serial/JTAG. Only the CDC pair is claimed, never JTAG.
class BenchUSB {
  constructor(onLine, onLost) {
    this.onLine=onLine;
    this.onLost=onLost;
    this.live=false;
    this.initialized=false;
  }
  async connect(authorizedDevice) {
    const device=authorizedDevice||await navigator.usb.requestDevice({filters:[{vendorId:0x303a,productId:0x1001}]});
    this.device=device;
    try {
      await device.open();
      if (!device.configuration) await device.selectConfiguration(1);
      const list=device.configuration.interfaces;
      const control=list.find(i=>i.alternate.interfaceClass===2 && i.alternate.interfaceSubclass===2);
      const data=list.find(i=>i.alternate.interfaceClass===10);
      if (!control || !data) throw Error("CDC serial interfaces missing. Use the native USB port.");
      const endpoint=dir=>data.alternate.endpoints.find(e=>e.direction===dir && e.type==="bulk");
      const input=endpoint("in"),output=endpoint("out");
      if (!input || !output) throw Error("Missing serial endpoints.");
      this.out=output.endpointNumber;
      await device.claimInterface(control.interfaceNumber);
      await device.claimInterface(data.interfaceNumber);
      const setup=async(request,value,bytes)=>{
        const r=await device.controlTransferOut({requestType:"class",recipient:"interface",
          request,value,index:control.interfaceNumber},bytes);
        if (r.status!=="ok") throw Error("USB configuration failed.");
      };
      await setup(0x20,0,new Uint8Array([0,194,1,0,0,0,8])); // 115200 8N1
      await setup(0x22,1,new Uint8Array()); // DTR only
      this.live=true;
      this.read(input);
    } catch(e) {
      await this.close();
      throw e;
    }
  }
  async read(input) {
    let buffer="", discard=false;
    const decoder=new TextDecoder();
    try {
      while(this.live) {
        const r=await this.device.transferIn(input.endpointNumber,input.packetSize);
        if(!this.live)return;
        if(r.status!=="ok" || !r.data)throw Error("USB read failed");
        buffer+=decoder.decode(r.data,{stream:true});
        let cut;
        while((cut=buffer.indexOf("\n"))>=0) {
          const line=buffer.slice(0,cut).trim();
          buffer=buffer.slice(cut+1);
          if(discard){discard=false;continue;}
          if(this.check && line==="IO4=0 IO5=0 running=0")this.check();
          this.motorStatus?.(line);
          if(line)this.onLine(line);
        }
        if(buffer.length>4096){buffer="";discard=true;this.onLine("invalid");}
      }
    } catch(e) {
      if(this.live){await this.close(); this.onLost(e);}
    }
  }
  async initialize(confirmed) {
    if(!this.live || this.check || this.initialized || !confirmed())throw Error("Reconnect to retry initialization.");
    let timer;
    const idle=new Promise(resolve=>{this.check=()=>resolve(true);timer=setTimeout(()=>resolve(false),1800);});
    try {
      const query=await this.device.transferOut(this.out,new Uint8Array([63,10]));
      if(query.status!=="ok" || !await idle || !this.live || !confirmed())
        throw Error("Idle bench status not confirmed. No initialization sent.");
      this.initialized=true;
      const init=await this.device.transferOut(this.out,new Uint8Array([105,10]));
      if(init.status!=="ok")throw Error("Sensor initialization failed.");
    } finally {clearTimeout(timer);this.check=null;}
  }
  async close() {
    this.live=false;
    if(this.device?.opened)await this.device.close().catch(()=>{});
  }
  async fixturePulse(direction, allowed) {
    if(!this.live||this.check||this.motorStatus||!["FWD","REV"].includes(direction)||!allowed())
      throw Error("Fixture drive is unavailable.");
    const idle="IO4=0 IO5=0 running=0";
    const active=direction==="FWD"?"IO4=1 IO5=0 running=1":"IO4=0 IO5=1 running=1";
    const write=async line=>{
      const result=await this.device.transferOut(this.out,new TextEncoder().encode(line+"\n"));
      if(result.status!=="ok")throw Error("USB drive command failed.");
    };
    const exchange=async (line, expected, ms)=>{
      let timeout;
      const observation=new Promise(resolve=>{
        this.motorStatus=text=>{if(text===expected)resolve(true);};
        timeout=setTimeout(()=>resolve(false),ms);
      });
      try {
        await write(line);
        if(!await observation)throw Error("Expected motor status was not received.");
      }finally{
        clearTimeout(timeout);
        this.motorStatus=null;
      }
    };
    let requested=false;
    try {
      await exchange("?",idle,450);
      if(!allowed())throw Error("Steering request expired before drive.");
      requested=true;
      await exchange(direction,active,300);
      const started=performance.now();
      while(allowed()&&performance.now()-started<150)
        await new Promise(resolve=>setTimeout(resolve,15));
    }finally{
      if(requested){
        // Sensor streaming can resume immediately after STOP. Wait for idle
        // status and rely on the firmware pulse limit if the link disappears.
        try{await exchange("STOP",idle,500);}
        catch{throw Error("Could not verify idle. Switch the motor pack off.");}
      }
    }
  }
}

class Records {
  constructor(session){this.session=session;this.rows=null;this.seq=0;}
  feed(line,now){
    line=line.trim();
    if(line.startsWith("{")){
      this.rows=null;
      let row;
      try {row=JSON.parse(line);}catch{return null;}
      if(row?.schema!==2 || !Number.isSafeInteger(row.tick_ms) || !Number.isSafeInteger(row.seq)
          || typeof row.session!=="string")return null;
      if(row.kind==="vl53l5cx" && (row.order!=="serial_row_major" || !Array.isArray(row.shape) || row.shape.join()!=="4,4"
          || !Array.isArray(row.raw_mm) || row.raw_mm.length!==16))return null;
      if(!["vl53l0x","vl53l5cx"].includes(row.kind))return null;
      return {row,now,timing:"device"};
    }
    const raw={schema:2,seq:++this.seq,tick_ms:now,session:this.session};
    if(line==="L5CX mm"){this.rows=[];return null;}
    const down=/^L0X mm=(\d+) timeout=(\d+)$/.exec(line);
    if(down){
      this.rows=null;
      return {now,timing:"arrival",row:{...raw,kind:"vl53l0x",raw_mm:Number(down[1]),timeout:!!Number(down[2])}};
    }
    if(!this.rows)return null;
    const values=line.split(/\s+/);
    if(values.length!==4 || values.some(x=>!/^(--|\d+)$/.test(x))){this.rows=null;return null;}
    this.rows.push(...values.map(x=>x==="--"?null:Number(x)));
    if(this.rows.length!==16)return null;
    const grid=this.rows;this.rows=null;
    return {now,timing:"arrival",row:{...raw,kind:"vl53l5cx",shape:[4,4],
      order:"serial_row_major",raw_mm:grid}};
  }
}
if(typeof module!=="undefined")module.exports={Records,BenchUSB};
