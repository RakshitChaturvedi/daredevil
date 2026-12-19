const assert=require("node:assert/strict");
const {test}=require("node:test");
const {GpsNavigator,usableFix}=require("./src/gps_navigation.js");
const m=1/111195;
const fix=(x,y,t,accuracy=4)=>({lng:x*m,lat:y*m,accuracy,timestamp:t});
function route(geometry=[[0,0],[0,40],[40,40]],steps=[{index:0,instruction:"Head north"},{index:1,instruction:"Turn right"},{index:2,instruction:"Arrive"}]){
  return {geometry:geometry.map(p=>p.map(v=>v*m)),steps,duration_s:80};
}
const near=(value,target,tolerance=1)=>assert(Math.abs(value-target)<tolerance,`${value} should be near ${target}`);
test("follows pedestrian geometry, keeps route at corners and ignores jitter inside accuracy",()=>{
  const nav=new GpsNavigator();nav.setRoute(route(),fix(0,0,1000),1000);
  near(nav.goal(1000).bearing,0);
  nav.update(fix(3,20,11000),11000);near(nav.goal(11000).bearing,0);
  nav.update(fix(0,35,20000),20000);near(nav.goal(20000).bearing,0);
  nav.update(fix(8,40,27000),27000);near(nav.goal(27000).bearing,90);
  near(nav.goal(27000).remaining_m,32);
});
test("detour freezes route progress, then resumes without changing destination",()=>{
  const nav=new GpsNavigator();nav.setRoute(route(),fix(0,0,1000),1000);
  nav.update(fix(0,10,5000),5000);nav.detour=true;
  nav.update(fix(2,15,9000),9000);near(nav.progress,10);
  nav.detour=false;nav.update(fix(0,19,12000),12000);near(nav.progress,19);
  assert.equal(nav.status,"walking");
});
test("three off-route fixes request reroute, stale or inaccurate fixes hold",()=>{
  const nav=new GpsNavigator();nav.setRoute(route(),fix(0,0,1000),1000);
  for(let t=5000;t<=15000;t+=5000)nav.update(fix(-45,5,t),t);
  assert.equal(nav.status,"off_route");assert(nav.needsReroute(15000));assert.equal(nav.goal(15000),null);
  nav.update(fix(0,10,20000,60),20000);assert.equal(nav.status,"gps_lost");
  nav.update(fix(0,10,21000),21000);assert.equal(nav.status,"walking");assert.equal(nav.goal(35000),null);
});
test("arrival needs two accurate fixes and does not occur during detour",()=>{
  const nav=new GpsNavigator();nav.setRoute(route([[0,0],[0,30]],[{index:0,instruction:"Head north"},{index:1,instruction:"Arrive"}]),fix(0,0,1000),1000);
  nav.detour=true;nav.update(fix(1,28,11000),11000);assert.equal(nav.status,"walking");
  nav.detour=false;nav.update(fix(0,28,12000),12000);assert.equal(nav.status,"walking");
  nav.update(fix(0,29,13000),13000);assert.equal(nav.status,"arrived");assert.equal(nav.goal(13000),null);
});
test("crossing instruction blocks guidance near crossing and old fixes are rejected",()=>{
  const nav=new GpsNavigator();nav.setRoute(route([[0,0],[0,20],[0,40]],[{index:0,instruction:"Head north"},{index:1,instruction:"Cross the road"},{index:2,instruction:"Arrive"}]),fix(0,0,1000),1000);
  assert.equal(nav.goal(1000).crossing,false);
  nav.update(fix(0,12,6000),6000);assert.equal(nav.goal(6000).crossing,true);
  assert.equal(usableFix(fix(0,10,1000),20000),false);
});

test("snapped route endpoint does not count as reaching a distant destination",()=>{
  const nav=new GpsNavigator(), path=route([[0,0],[0,30]]);
  path.steps=[{index:0,instruction:"Head north"},{index:1,instruction:"Arrive"}];path.destination=[0,60*m];
  nav.setRoute(path,fix(0,0,1000),1000);
  nav.update(fix(0,29,11000),11000);
  assert.equal(nav.status,"route_end");assert.equal(nav.goal(11000),null);
});

test("next segment heading becomes available at a precise corner fix before turning",()=>{
  const nav=new GpsNavigator();nav.setRoute(route(),fix(0,0,1000),1000);
  nav.update(fix(0,20,11000),11000);nav.update(fix(0,38,21000,4),21000);
  near(nav.goal(21000).bearing,90);
  nav.update(fix(0,38,22000,15),22000);assert.equal(nav.goal(22000).turn_uncertain,true);
});
