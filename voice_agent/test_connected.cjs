const assert = require("node:assert/strict");
const fs = require("node:fs");
const { test } = require("node:test");
const vm = require("node:vm");
const path = require("node:path");

const html = fs.readFileSync(path.join(__dirname, "static/index.html"), "utf8");
const script = html.split("<script>")[1].split("</script>")[0];

function deferred() {
  let resolve;
  const promise = new Promise((done) => { resolve = done; });
  return { promise, resolve };
}

function setup() {
  const elements = new Map();
  const timers = new Map();
  const requests = [];
  let time = 1000;
  let nextTimer = 0;
  let transcript = "";
  let speech;
  const element = (id) => {
    if (!elements.has(id)) elements.set(id, {
      value: id === "lang-select" ? "en-IN" : "22", style: {}, classList: { add() {}, remove() {} },
      addEventListener() {}, appendChild() {}, replaceChildren() {}, pause() {},
    });
    return elements.get(id);
  };
  const schedule = (callback, delay, repeats = false) => {
    const id = ++nextTimer;
    timers.set(id, { callback, time: time + delay, delay, repeats });
    return id;
  };
  const payloads = {
    "/api/config": { sttProvider: "local", ttsProvider: "browser", localSttLangs: ["en-IN"] },
    "/api/state": { cane: {}, nav: {}, sos: {} },
    "/api/cane": { spoken: "Cane battery 82 percent." },
    "/api/sos": { spoken: "SOS cancelled." },
  };
  const context = vm.createContext({
    document: { getElementById: element, createElement: () => element(Symbol()), addEventListener() {} },
    window: {}, navigator: {}, AbortSignal,
    Date: class extends Date { static now() { return time; } },
    setTimeout: schedule, clearTimeout: (id) => timers.delete(id),
    setInterval: (callback, delay) => schedule(callback, delay, true), clearInterval: (id) => timers.delete(id),
    fetch: async (url, options) => {
      const body = typeof options?.body === "string" ? JSON.parse(options.body) : options?.body;
      requests.push({ url, body });
      let result = payloads[url];
      if (url.startsWith("/api/stt?")) result = { transcript };
      if (url === "/api/chat") result = body.question === "send an sos"
        ? { action: "sos", params: { type: "trigger" } }
        : { action: "cane", params: { type: "status" } };
      if (url === "/api/chat" && body.question === "background conversation") {
        result = { action: "reply", reply: "Try a local command.", unrecognized: true };
      }
      return { ok: true, json: async () => result };
    },
    speak: () => speech?.promise,
  });
  const run = (source) => vm.runInContext(source, context);
  run(script);
  run(`speakAsync = async () => { setAgentState("SPEAKING"); await speak(); };
       playEarcon = () => {};
       ensureVadWorkletRunning = async () => true;`);
  const settle = () => new Promise((resolve) => setImmediate(resolve));
  async function advance(ms) {
    const end = time + ms;
    while (true) {
      const next = [...timers.entries()].sort(([, a], [, b]) => a.time - b.time)[0];
      if (!next || next[1].time > end) break;
      const [id, timer] = next;
      time = timer.time;
      if (timer.repeats) timer.time += timer.delay;
      else timers.delete(id);
      void timer.callback();
      await settle();
    }
    time = end;
  }
  function frames(rms, count) {
    run(`for (let i = 0; i < ${count}; i++) onVadFrame(${rms}, new Int16Array(320));`);
  }
  return { run, requests, element, advance, frames, settle,
    transcript: (value) => { transcript = value; }, speech: (value) => { speech = value; } };
}
const child = require("node:child_process");
const readline = require("node:readline");
test("C++ fixture > actual phone handler > heartbeat and voice stop > C++ gate",async()=>{
 const app=setup();
 const htmlPath=path.join(__dirname,'static/index.html');
 const embedded=fs.readFileSync(htmlPath,'utf8').split('<!-- Sarathi BLE -->')[1].split('<script>')[1].split('</script>')[0];
 const tests=path.resolve(__dirname,'../ble_comm/tests');
 const p=child.spawn(path.join(tests,process.platform==='win32'?'offline.exe':'offline'));
 let diagnostic="",spawnError;
 p.stderr.on("data",chunk=>{diagnostic=(diagnostic+chunk).slice(-2048);});
 p.on("error",err=>{spawnError=err;});
 p.stdin.on("error",err=>{diagnostic+=err.message;});
 const closed=new Promise(resolve=>p.once("close",resolve));
 const iter=readline.createInterface({input:p.stdout})[Symbol.asyncIterator]();
 async function ask(line){
   p.stdin.write(line+'\n');
   const result=await iter.next();
   if(result.done){
     const code=await closed;
     throw new Error("offline fixture ended before reply, exit 0x"+(code>>>0).toString(16)+" "+(spawnError?.message||diagnostic)+" Run test_connected.ps1 to rebuild.");
   }
   return result.value.trim().split(/ +/);
 }
 try{
  app.run("window=globalThis;performance={now:()=>Date.now()};let sent=[],alerts=[],receive; speakWithBrowserAsync=(text)=>alerts.push(text)");
  app.run("const mock={connected:true,connect:async()=>mock,getPrimaryService:async()=>mock,getCharacteristic:async()=>mock,addEventListener:(name,cb)=>{if(name==='characteristicvaluechanged')receive=cb},startNotifications:async()=>{},writeValueWithResponse:async b=>sent.push(Array.from(b)),disconnect:()=>{mock.connected=false}};navigator.bluetooth={requestDevice:async()=>({gatt:mock,addEventListener(){}})};");
  app.run(embedded);
  await app.run("document.getElementById('ble-pair').onclick()");
  let timings=[];
  const line=i=>'frame '+i+' '+(128*i)+' '+(i?256:0)+' 1106 800 '+'800 800 2000 2000 '.repeat(4);
  for(let i=0;i<1000;i++){
    const start=performance.now();
    const [hex]=await ask(line(i));
    const b=Buffer.from(hex,'hex');
    const emit=buf=>app.run("receive({target:{value:new DataView(Uint8Array.from(["+Array.from(buf)+"]).buffer)}})");
    emit(b);
    await app.settle();
    const ack=Buffer.from(app.run('sent.shift()')).toString('hex');
    assert.equal((await ask('ack '+(i*128+1)+' '+ack))[0],'1');
    timings.push(performance.now()-start);
    if(i===1){
      emit(b);b[6]^=1;emit(b);
      assert.equal(app.run('sent.length'),0);
    }
  }
  assert.equal(app.run('alerts.length'),1);
  await app.run('askBrain("cane status",false)');
  await app.run('askBrain("stop cane",false)');
  await app.settle();
  const cmd=Buffer.from(app.run('sent.shift()')).toString('hex');
  assert.equal((await ask('ack 127880 '+cmd))[0],'2');
  const [hex]=await ask(line(1000));
  assert.equal(Buffer.from(hex,'hex')[16],0);
  assert.equal(Buffer.from(hex,'hex')[7],8);
  assert.equal(app.requests.filter(r=>['/api/chat','/api/cane'].includes(r.url)).length,0);
  await app.advance(700);
  assert.equal(app.run('mock.connected'),false);
  timings.sort((a,b)=>a-b);
  const stats={frames:1000,median_ms:timings[499],p95_ms:timings[949],p99_ms:timings[989],max_ms:timings[999]};
  console.log(stats);
  fs.writeFileSync(path.join(tests,'browser_metrics.json'),JSON.stringify(stats,null,2));
 }finally{p.stdin.end();p.kill();}
});
