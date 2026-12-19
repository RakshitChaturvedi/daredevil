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

test("hands-free ignores noise, routes PCM like text, and listens again after each turn", async () => {
  const app = setup();
  await app.run("startHandsFree()");
  await app.advance(100);
  app.frames(0.1, 5);
  app.frames(0, 65);
  assert.equal(app.requests.filter(({ url }) => url.startsWith("/api/stt")).length, 0);
  app.transcript("");
  app.frames(0.1, 8);
  app.frames(0, 60);
  await app.settle();
  await app.advance(250);
  assert.equal(app.run("agentState"), "LISTENING");
  app.transcript("cane battery");
  app.frames(0.1, 8);
  app.frames(0, 60);
  await app.settle();
  await app.advance(350);
  assert.equal(app.run("agentState"), "LISTENING");
  await app.run('askBrain("cane battery", false)');
  assert.deepEqual(app.requests.filter(({ url }) => url === "/api/chat").map(({ body }) => body.question), ["cane battery", "cane battery"]);
  assert.equal(app.requests.filter(({ url }) => url === "/api/cane").length, 2);
});

test("wake word gates voice on start and after expiry, and text bypasses it", async () => {
  const app = setup();
  app.element("wake-word-chk").checked = true;
  await app.run("startHandsFree()");
  await app.advance(100);
  await app.run('askBrain("cane battery", true)');
  assert.equal(app.requests.filter(({ url }) => url === "/api/chat").length, 0);
  await app.run('askBrain("Hey Sarathi!", true)');
  await app.run('askBrain("cane battery", true)');
  await app.advance(16000);
  await app.run('askBrain("cane battery", true)');
  await app.run('askBrain("cane battery", false)');
  await app.run('askBrain("cane battery", true)');
  assert.equal(app.requests.filter(({ url }) => url === "/api/chat").length, 2);
});

test("background conversation does not speak back or renew the wake window", async () => {
  const app = setup();
  app.element("wake-word-chk").checked = true;
  await app.run("startHandsFree()");
  await app.advance(100);
  await app.run('askBrain("Hey Sarathi!", true)');
  const deadline = app.run("wakeWindowUntil");
  await app.advance(2000);
  app.run('speakAsync = async () => { throw new Error("Unexpected speech"); };');
  await app.run('askBrain("background conversation", true)');
  assert.equal(app.run("wakeWindowUntil"), deadline);
  await app.advance(150);
  assert.equal(app.run("agentState"), "LISTENING");
});

test("stop invalidates pending microphone setup without restarting listening", async () => {
  const app = setup();
  app.run("var grantMic; ensureVadWorkletRunning = () => new Promise(resolve => { grantMic = resolve; })");
  await app.run("startHandsFree()");
  await app.advance(100);
  await app.run("stopHandsFree()");
  app.run("grantMic(true)");
  await app.settle();
  assert.equal(app.run("agentState"), "IDLE");
  assert.equal(app.run("handsFreeActive"), false);
});

test("stop ignores an STT result received after the interruption", async () => {
  const app = setup();
  app.transcript("cane battery");
  app.run(`var finishStt;
    const normalFetch = fetch;
    fetch = async (url, options) => {
      if (url.startsWith("/api/stt?")) await new Promise(resolve => { finishStt = resolve; });
      return normalFetch(url, options);
    };`);
  await app.run("startHandsFree()");
  await app.advance(100);
  app.frames(0.1, 8);
  app.frames(0, 60);
  assert.equal(app.run("agentState"), "PROCESSING");
  await app.run("stopHandsFree()");
  app.run("finishStt()");
  await app.settle();
  assert.equal(app.requests.filter(({ url }) => url === "/api/chat").length, 0);
  assert.equal(app.run("agentState"), "IDLE");
});

test("a continuous signal is capped at twelve seconds", async () => {
  const app = setup();
  await app.run("startHandsFree()");
  await app.advance(100);
  app.frames(0.1, 650);
  await app.settle();
  const audio = app.requests.filter(({ url }) => url.startsWith("/api/stt"));
  assert.equal(audio.length, 1);
  assert.equal(audio[0].body.byteLength, 16000 * 12 * 2);
});

test("SOS provides five seconds after the prompt and voice cancel bypasses wake-word gating", async () => {
  const app = setup();
  const prompt = deferred();
  app.element("wake-word-chk").checked = true;
  app.speech(prompt);
  const turn = app.run('askBrain("send an sos", false)');
  await app.settle();
  await app.advance(6000);
  assert.equal(app.run("sosPending"), true);
  assert.equal(app.run("sosSecondsLeft"), 5);
  app.speech(null);
  prompt.resolve();
  await turn;
  await app.advance(4000);
  await app.run('askBrain("cancel", true)');
  await app.advance(2000);
  assert.deepEqual(app.requests.filter(({ url }) => url === "/api/sos").map(({ body }) => body.action), ["cancel"]);
  assert.equal(app.run("sosPending"), false);
});

test("spoken choice confirms the destination and Stop releases the GPS watch", async () => {
  const app = setup();
  app.run(`var watched = 0, stopped = [], fixCallback;
    navigator.geolocation = {
      getCurrentPosition: (success) => success({coords: {latitude: 12, longitude: 77, accuracy: 5}, timestamp: Date.now()}),
      watchPosition: (success) => { fixCallback = success; return ++watched; },
      clearWatch: (id) => stopped.push(id),
    };
    const ordinaryFetch = fetch;
    fetch = async (url, options) => {
      if (url === "/api/chat" && JSON.parse(options.body).question === "stop navigation") {
        return {ok: true, json: async () => ({action: "nav", params: {type: "stop"}})};
      }
      if (url !== "/api/nav") return ordinaryFetch(url, options);
      return ordinaryFetch(url, options).then(async () => {
        const {action} = JSON.parse(options.body);
        return {ok: true, json: async () => ({nav: {active: action !== "stop", destination: "Market", etaMin: 2}, spoken: ""})};
      });
    };`);
  app.element("wake-word-chk").checked = true;
  await app.run("startHandsFree()");
  await app.advance(100);
  app.run('renderNavigation({active: false, choices: ["Station", "Market"], selectionId: 42})');
  await app.run('askBrain("option two", true)');
  const selection = app.requests.find(({ url }) => url === "/api/nav").body;
  assert.equal(selection.choice, 2);
  assert.equal(selection.selectionId, 42);
  assert.equal(selection.accuracy, 5);
  assert.equal(app.run("watched"), 1);
  await app.run('askBrain("stop navigation", false)');
  assert.equal(app.run("stopped[0]"), 1);
  app.run('fixCallback({coords: {latitude: 12, longitude: 77, accuracy: 5}, timestamp: Date.now()})');
  assert.equal(app.requests.filter(({ body }) => body?.action === "position").length, 0);
});

test("live location displays the reported accuracy and distinguishes blocked access", async () => {
  const app = setup();
  app.run(`navigator.geolocation = {getCurrentPosition: success => success({
    coords: { latitude: 12, longitude: 77, accuracy: 72 }, timestamp: Date.now(),
  })}`);
  await app.run("getGpsCoords({display: true, precise: false})");
  assert.match(app.element("location-status").textContent, /12\.0000, 77\.0000.*±72 m.*needs ±40 m/);
  app.run("navigator.geolocation.getCurrentPosition = (_, failure) => failure({code: 1})");
  await app.run("getGpsCoords({display: true})");
  assert.match(app.element("location-status").textContent, /access is blocked/);
});
