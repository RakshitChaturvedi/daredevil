"use strict";
const SENSOR_SERVICE="bf081120-5aaa-4911-a231-8885a4115210";
const SENSOR_READ="bf081121-5aaa-4911-a231-8885a4115210";
function decodeBlePair(view){
  if(view.byteLength!==56||view.getUint8(0)!==2||view.getUint8(1)>1)return null;
  const boot=view.getUint32(2,true),floorSeq=view.getUint32(6,true),frontSeq=view.getUint32(10,true),floorTick=view.getUint32(14,true),frontTick=view.getUint32(18,true);
  if(!boot||frontSeq!==floorSeq+1||frontTick<floorTick||frontTick-floorTick>150)return null;
  const common={schema:2,session:boot.toString(16)};
  const raw=Array.from({length:16},(_,i)=>{const v=view.getUint16(24+2*i,true);return v===65535?null:v;});
  return [{...common,kind:"vl53l0x",seq:floorSeq,tick_ms:floorTick,raw_mm:view.getUint16(22,true),timeout:!!view.getUint8(1)},
    {...common,kind:"vl53l5cx",seq:frontSeq,tick_ms:frontTick,shape:[4,4],order:"serial_row_major",raw_mm:raw}];
}
class BenchBLE {
  constructor(onLine,onLost){this.onLine=onLine;this.onLost=onLost;this.live=false;this.initialized=true;this.last=null;}
  static async choose(){
    if(!navigator.bluetooth)throw Error("Bluetooth access is unavailable. Open Android Chrome and enable Bluetooth.");
    return navigator.bluetooth.requestDevice({filters:[{services:[SENSOR_SERVICE]},{name:"Sarathi-Sensors"}],optionalServices:[SENSOR_SERVICE]});
  }
  async connect(device){
    this.device=device||await BenchBLE.choose();
    const disconnected=()=>{if(this.live){this.live=false;clearTimeout(this.timer);this.onLost();}};
    this.disconnected=disconnected;this.device.addEventListener("gattserverdisconnected",disconnected);
    try{
      const service=await (await this.device.gatt.connect()).getPrimaryService(SENSOR_SERVICE);
      this.characteristic=await service.getCharacteristic(SENSOR_READ);this.live=true;void this.poll();
    }catch(e){await this.close();throw e;}
  }
  async poll(){
    if(!this.live)return;
    try{
      const pair=decodeBlePair(await this.characteristic.readValue());
      if(!this.live)return;
      if(pair){const front=pair[1];
        if(this.last&&front.session!==this.last.session){await this.close();this.onLost();return;}
        if(!this.last||front.seq>this.last.seq){this.last=front;for(const row of pair)this.onLine(JSON.stringify(row));}
      }
      if(this.live)this.timer=setTimeout(()=>this.poll(),180);
    }catch(e){if(this.live){await this.close();this.onLost(e);}}
  }
  async close(){this.live=false;clearTimeout(this.timer);if(this.device){this.device.removeEventListener("gattserverdisconnected",this.disconnected);if(this.device.gatt.connected)this.device.gatt.disconnect();}}
}
if(typeof module!=="undefined")module.exports={decodeBlePair,BenchBLE};

class BenchRelay {
  constructor(onLine,onLost){this.onLine=onLine;this.onLost=onLost;this.live=false;this.initialized=true;this.last=null;}
  async connect(){this.live=true;void this.poll();}
  async poll(){
    if(!this.live)return;
    try{
      const start=performance.now(),result=await post("relay",{});
      if(!this.live)return;
      const rows=result.rows;
      if(rows.length===2&&result.age_ms>=0&&result.age_ms+performance.now()-start<400){
        const front=rows[1];
        if(this.last&&front.session!==this.last.session){await this.close();this.onLost();return;}
        if(!this.last||front.seq>this.last.seq){this.last=front;for(const row of rows)this.onLine(JSON.stringify(row));}
      }
      if(this.live)this.timer=setTimeout(()=>this.poll(),170);
    }catch(e){if(this.live){await this.close();this.onLost(e);}}
  }
  async close(){this.live=false;clearTimeout(this.timer);}
}
