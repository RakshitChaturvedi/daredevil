const assert=require("node:assert/strict");
const {test}=require("node:test");
const {IndoorPlan}=require("./src/indoor_navigation.js");
const {parseCaneCommand}=require("./src/voice_commands.js");
test("map selection and actual route-frame position",()=>{
  const plan=new IndoorPlan();assert(plan.setPoint("start",1,1));assert(plan.setPoint("destination",1,5));
  assert.equal(plan.length,4);assert.deepEqual(plan.position(1,2),{x:0,y:3});
  assert.deepEqual(plan.position(0,4),{x:1,y:5});assert(!plan.setPoint("start",7,1));
});
test("indoor voice commands",()=>{
  assert.deepEqual(parseCaneCommand("Sarathi set starting point"),{kind:"mark_start"});
  assert.deepEqual(parseCaneCommand("Sarathi mark destination"),{kind:"mark_destination"});
  assert.deepEqual(parseCaneCommand("Sarathi start indoor navigation"),{kind:"navigate"});
  assert.deepEqual(parseCaneCommand("Sarathi where am I right now?"),{kind:"status"});
  assert.deepEqual(parseCaneCommand("Sarathi stop"),{kind:"stop"});
  assert.deepEqual(parseCaneCommand("Sarathi pause"),{kind:"pause"});
  assert.deepEqual(parseCaneCommand("Sarathi resume navigation"),{kind:"resume"});
  assert.deepEqual(parseCaneCommand("Sarathi repeat that"),{kind:"repeat"});
  assert.deepEqual(parseCaneCommand("Sarathi navigate to JNTU"),{kind:"navigate",target:"jntu"});
});

test("physical point marking derives route length from estimated displacement",()=>{
  const plan=new IndoorPlan();assert(plan.recordWalk(1.2,1.6));assert(Math.abs(plan.length-2)<1e-8);
  assert(!plan.recordWalk(0,0));assert(!plan.recordWalk(6,0));
  assert.deepEqual(parseCaneCommand("Sarathi mark start here"),{kind:"mark_start"});
  assert.deepEqual(parseCaneCommand("Sarathi record destination here"),{kind:"mark_destination"});
});
