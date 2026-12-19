const assert=require("node:assert/strict");
const {test}=require("node:test");
const {PathTracker}=require("./src/path_tracker.js");
const sample=(tracker,z,yaw,t)=>tracker.ingest({x:0,y:0,z},yaw,t);
function step(tracker,yaw,t){sample(tracker,9.8,yaw,t);sample(tracker,12,yaw,t+100);sample(tracker,9.8,yaw,t+200);}
test("calibrated steps measure signed displacement in the original frame",()=>{
  const tracker=new PathTracker();assert(tracker.start(0,.6,0));
  step(tracker,90,100);step(tracker,0,500);step(tracker,270,900);
  const pose=tracker.snapshot(1100,10000);
  assert.equal(tracker.steps,3);assert(Math.abs(pose.x_m)<1e-9);assert(Math.abs(pose.y_m-.6)<1e-9);
  assert.equal(pose.reference_yaw,0);
});
test("motion loss and invalid heading invalidate the estimate until reset",()=>{
  const tracker=new PathTracker();tracker.start(0,.6,0);
  sample(tracker,9.8,0,100);
  assert.equal(tracker.snapshot(700,10000).valid,false);
  sample(tracker,9.8,0,800);assert.equal(tracker.snapshot(800,10000).valid,false);
  tracker.start(12,.6,900);sample(tracker,9.8,NaN,1000);assert.equal(tracker.snapshot(1000,10000).valid,false);
});
