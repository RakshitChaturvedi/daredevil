const test=require('node:test');
const assert=require('node:assert/strict');
const {Records,BenchUSB}=require('./src/usb.js');
const {cameraOrientation,headingDelta,turnReached,mayCueAfterTurn}=require('./src/orientation.js');

test("fixture uses the selected direction once and verifies STOP",async()=>{
  const port=new BenchUSB(()=>{},()=>{});
  let allowed=true;
  const lines=[];
  port.live=true;
  port.device={transferOut:async(_,bytes)=>{
    const command=Buffer.from(bytes).toString().trim();
    lines.push(command);
    if(command==="REV"){
      port.motorStatus("IO4=0 IO5=1 running=1");
      allowed=false;
    }else port.motorStatus("IO4=0 IO5=0 running=0");
    return {status:"ok"};
  }};
  await port.fixturePulse("REV",()=>allowed);
  assert.deepEqual(lines,["?","REV","STOP"]);
  await assert.rejects(port.fixturePulse("FWD",()=>allowed));
  assert.deepEqual(lines,["?","REV","STOP"]);
});

test("losing authorization during the idle check sends no drive",async()=>{
  const port=new BenchUSB(()=>{},()=>{});
  const lines=[];
  let allowed=true;
  port.live=true;
  port.device={transferOut:async(_,bytes)=>{
    lines.push(Buffer.from(bytes).toString().trim());
    allowed=false;
    port.motorStatus("IO4=0 IO5=0 running=0");
    return {status:"ok"};
  }};
  await assert.rejects(port.fixturePulse("FWD",()=>allowed),/expired/);
  assert.deepEqual(lines,["?"]);
});

test('completed scan requires a new image and substantial evidence to repeat',()=>{
  const done={degrees:15,finishedAt:1000,columns:[650,710,1800,1900]};
  assert.equal(mayCueAfterTurn(done,15,null),false);
  assert.equal(mayCueAfterTurn(done,-15,{cameraAt:1000,columns:[850,920,620,640]}),false);
  assert.equal(mayCueAfterTurn(done,15,{cameraAt:1200,columns:[640,760,1820,1910]}),false);
  assert.equal(mayCueAfterTurn(done,15,{cameraAt:1200,columns:[null,null,1800,1900]}),false);
  assert.equal(mayCueAfterTurn(done,15,{cameraAt:1200,columns:[990,1010,1800,1900]}),true);
  assert.equal(mayCueAfterTurn(done,-15,{cameraAt:1200,columns:[1800,1790,620,640]}),true);
});

test('rear-facing heading works across north and distinguishes tilt from a turn',()=>{
  const pose=(alpha,beta,gamma=0)=>cameraOrientation({alpha,beta,gamma});
  assert.equal(pose(0,90).yaw,0);
  assert.equal(pose(345,90).yaw,15);
  assert.equal(pose(15,90).yaw,345);
  assert.equal(pose(0,75).yaw,0);
  assert.ok(Math.abs(pose(0,75).pitch+15)<0.01);
  assert.equal(pose(0,0),null);
  assert.equal(pose(null,90),null);
  assert.equal(headingDelta(5,350),15);
  assert.equal(headingDelta(350,5),-15);
  assert.equal(turnReached(15,15),true);
  assert.equal(turnReached(-15,15),false);
  assert.equal(turnReached(-10,-15),false);
});

test('preserve raw serial order, blanks and range timeout',()=>{
  const d=new Records('boot');
  let record;
  for(const row of ['L5CX mm','1 2 3 4','5 6 -- 8','9 10 11 12','13 14 15 16'])record=d.feed(row,500);
  assert.deepEqual(record.row.raw_mm,[1,2,3,4,5,6,null,8,9,10,11,12,13,14,15,16]);
  assert.equal(record.timing,'arrival');
  assert.equal(d.feed('L0X mm=8190 timeout=1',600).row.timeout,true);
  for(const row of ['L5CX mm','1 2 3 4','bad line','1 2 3 4','5 6 7 8','9 10 11 12'])
    assert.equal(d.feed(row,700),null);
});
test('device stamps and exact grid shape required',()=>{
  const d=new Records('boot');
  const grid={schema:2,session:'device',seq:5,tick_ms:128,kind:'vl53l5cx',
    shape:[4,4],order:'serial_row_major',raw_mm:Array(16).fill(1440)};
  assert.deepEqual(d.feed(JSON.stringify(grid),999),{timing:'device',row:grid,now:999});
  for(const update of [{shape:[8,8]},{order:'mounted'},{seq:null},{kind:'motor_gpio'}])
    assert.equal(d.feed(JSON.stringify({...grid,...update}),999),null);
});
test('initialization requires a verified idle reply and can only run once', async()=>{
  const port=new BenchUSB(()=>{},()=>{});
  const sent=[];
  port.live=true;port.device={transferOut:async(_,data)=>{
    sent.push(Buffer.from(data).toString());
    if(sent.length===1)port.check();
    return {status:'ok'};
  }};
  await port.initialize(()=>true);
  await assert.rejects(port.initialize(()=>true));
  assert.deepEqual(sent,['?\n','i\n']);
});
test('USB failure does not issue initialization',async()=>{
  const port=new BenchUSB(()=>{},()=>{});
  const sent=[];
  port.live=true;port.device={transferOut:async(_,data)=>{
    sent.push(Buffer.from(data).toString());return {status:'stall'};
  }};
  await assert.rejects(port.initialize(()=>true));
  assert.deepEqual(sent,['?\n']);
});
test('withdrawing confirmation while waiting for idle cancels initialization',async()=>{
  const port=new BenchUSB(()=>{},()=>{});
  const sent=[];
  let confirmed=true;
  port.live=true;port.device={transferOut:async(_,data)=>{
    sent.push(Buffer.from(data).toString());
    confirmed=false;port.check();return {status:'ok'};
  }};
  await assert.rejects(port.initialize(()=>confirmed));
  assert.deepEqual(sent,['?\n']);
});
test('split USB packets form one frame, JTAG interface remains unclaimed',async()=>{
  const claimed=[],lines=[],ctrl=[];
  const encoder=new TextEncoder();
  const chunks=['L5CX m','m\r\n1 2 3 4\n5 6 7 8\n9 10',' 11 12\n13 14 15 16\n'];
  const dev={
    open:async()=>{dev.opened=true;},close:async()=>{dev.opened=false;},
    configuration:{interfaces:[
      {interfaceNumber:0,alternate:{interfaceClass:2,interfaceSubclass:2}},
      {interfaceNumber:1,alternate:{interfaceClass:10,endpoints:[
        {type:'bulk',direction:'in',endpointNumber:1,packetSize:64},
        {type:'bulk',direction:'out',endpointNumber:1}]}},
      {interfaceNumber:2,alternate:{interfaceClass:255}}]},
    claimInterface:async i=>claimed.push(i),
    controlTransferOut:async q=>{ctrl.push([q.request,q.value]);return {status:'ok'};},
    transferIn:async()=>{
      if(!chunks.length)throw Error('disconnected');
      return {status:'ok',data:new DataView(encoder.encode(chunks.shift()).buffer)};
    }
  };
  const fake={requestDevice:async opts=>{
    assert.deepEqual(opts.filters,[{vendorId:0x303a,productId:0x1001}]);return dev;
  }};
  Object.defineProperty(globalThis,'navigator',{configurable:true,value:{usb:fake}});
  let done;
  const lost=new Promise(resolve=>done=resolve);
  const port=new BenchUSB(line=>lines.push(line),done);
  await port.connect();await lost;
  assert.deepEqual(lines,['L5CX mm','1 2 3 4','5 6 7 8','9 10 11 12','13 14 15 16']);
  assert.deepEqual(claimed,[0,1]);
  assert.deepEqual(ctrl,[[32,0],[34,1]]);
  assert.equal(port.live,false);
});
