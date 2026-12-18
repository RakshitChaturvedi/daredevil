/* Local Web Bluetooth central. The packaging script embeds this file into index.html. */
(function (root) {
  const uuid=n=>'bf08110'+n+'-5aaa-4911-a231-8885a4115210';
  const labels=['Calibration needed','No current warning','Obstacle ahead','Possible drop. Stop','Possible step or blocked floor sensor. Stop','Sensor fault. Stop','Object detected by sonar. Stop','Sensors disagree. Stop','Drive inhibited','Caution'];
  function crc(b) {
    let c=65535;
    for (const x of b) {
      c^=x<<8;
      for(let j=0;j<8;j++)c=((c<<1)^((c&32768)?0x1021:0))&65535;
    }
    return c;
  }
  class Codec {
    decode(b) {
      const v=new DataView(b.buffer,b.byteOffset,b.length);
      if(b.length!==20 || b[0]!==1 || crc(b.slice(0,18))!==v.getUint16(18,true))throw Error('Invalid frame');
      const id=v.getUint32(1,true),seq=v.getUint16(5,true),delta=this.last?(seq-this.last.seq)&65535:1;
      const mm=[8,10,12,14].map(i=>v.getUint16(i,true)), pwm=v.getInt8(16);
      if(!id || (this.last&&this.last.id!==id)||!delta||delta>=32768||!labels[b[7]]||b[17]>3||Math.abs(pwm)>64||Math.max(...mm)>4000)throw Error('Rejected frame');
      return this.last={id,seq,code:b[7],text:labels[b[7]],mm,pwm,armed:!!(b[17]&1),live:!!(b[17]&2),missing:delta-1};
    }
    reply(stop=false){
      const b=new Uint8Array(10),v=new DataView(b.buffer);
      b[0]=1;v.setUint32(1,this.last.id,true);v.setUint16(5,this.last.seq,true);b[7]=+stop;
      v.setUint16(8,crc(b.slice(0,8)),true);return b;
    }
  }
  if(typeof module!=='undefined'){module.exports={Codec,crc};return;}
  const el=id=>document.getElementById(id), status=el('ble-state'), pair=el('ble-pair');
  let device,rx,codec,seen=0,lastCode=-1,busy=false,halt=false,ever=false;
  const show=s=>status.textContent=s;
  function close(){
    if(device?.gatt.connected)device.gatt.disconnect();
    rx=null;seen=0;pair.disabled=false;show('Disconnected. Verify the physical stop.');
  }
  async function write(){
    if(!rx||!codec.last||busy)return;
    busy=true;
    const stopping=halt;
    try{await rx.writeValueWithResponse(codec.reply(stopping));}
    catch{close();}
    finally{busy=false;if(!stopping&&halt&&rx)void write();}
  }
  root.caneBLE={
    active:()=>ever,
    status:()=>seen&&performance.now()-seen<500?status.textContent:'No recent cane telemetry. Check the physical stop.',
    stop:()=>{
      halt=true;
      if(!rx||!codec?.last)return 'No live cane connection. Use the physical stop.';
      void write();return 'Stop requested. Verify the physical stop.';
    }
  };
  pair.onclick=async()=>{
    pair.disabled=true;
    try{
      if(!navigator.bluetooth)throw Error('Web Bluetooth unavailable. Use a supported secure browser.');
      device=await navigator.bluetooth.requestDevice({filters:[{name:'Sarathi-S3'}],optionalServices:[uuid(0)]});
      ever=true;codec=new Codec();halt=false;lastCode=-1;
      device.addEventListener('gattserverdisconnected',()=>{if(!device.gatt.connected)close();},{once:true});
      const service=await (await device.gatt.connect()).getPrimaryService(uuid(0));
      rx=await service.getCharacteristic(uuid(2));
      const tx=await service.getCharacteristic(uuid(1));
      tx.addEventListener('characteristicvaluechanged',ev=>{
        const v=ev.target.value;
        let msg;
        try{msg=codec.decode(new Uint8Array(v.buffer,v.byteOffset,v.byteLength));}catch{return;}
        seen=performance.now();void write();
        const [left,right,floor,sonar]=msg.mm;
        show(msg.text+'. '+(msg.armed?'Armed':'Disarmed')+'. Left '+left+', right '+right+', floor '+floor+', sonar '+sonar+' mm. PWM '+msg.pwm+'.');
        if(msg.code!==lastCode && msg.code>=2 && msg.code<=8){
          void speakWithBrowserAsync(msg.text,'en-IN');
        }
        lastCode=msg.code;
      });
      show('Waiting for data');await tx.startNotifications();
    }catch(e){close();show('Connection failed. '+e.message);}
  };
  el('ble-stop').onclick=()=>show(root.caneBLE.stop());
  setInterval(()=>{if(seen&&performance.now()-seen>500)close();},100);
  document.addEventListener('visibilitychange',()=>{if(document.hidden&&rx){root.caneBLE.stop();close();}});
})(globalThis);
