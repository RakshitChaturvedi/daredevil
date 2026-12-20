"use strict";
const GPS_MAX_AGE=12000, GPS_MAX_ACCURACY=25;
const wrap=angle=>((angle%360)+360)%360;
const distance=(a,b)=>Math.hypot(b[0]-a[0],b[1]-a[1]);
const bearing=(a,b)=>wrap(Math.atan2(b[0]-a[0],b[1]-a[1])*180/Math.PI);
const crossingText=text=>/\b(cross(?:ing|walk)?|zebra|traffic (?:light|signal)|intersection|roundabout)\b/i.test(text||"");
function usableFix(fix,now){
  return !!fix&&[fix.lng,fix.lat,fix.accuracy,fix.timestamp].every(Number.isFinite)
    &&Math.abs(fix.lng)<=180&&Math.abs(fix.lat)<=90&&fix.accuracy>=0&&fix.accuracy<=GPS_MAX_ACCURACY
    &&now-fix.timestamp>=-2000&&now-fix.timestamp<=GPS_MAX_AGE;
}
function localPoint(origin,point){
  const lng=(point[0]-origin[0]+540)%360-180;
  return [lng*111195*Math.cos(origin[1]*Math.PI/180),(point[1]-origin[1])*111195];
}
class GpsNavigator {
  constructor(){this.reset();}
  reset(){this.route=null;this.status="idle";this.progress=0;this.fix=null;this.match=null;this.offCount=0;this.arrivalCount=0;this.detour=false;this.lastReroute=-Infinity;}
  setRoute(route,fix,now){
    if(!usableFix(fix,now)||!Array.isArray(route?.geometry)||route.geometry.length<2||!Array.isArray(route.steps)||!route.steps.length)throw Error("Incomplete route or GPS fix.");
    const coordinates=route.geometry;
    if(coordinates.some(p=>!Array.isArray(p)||p.length!==2||!p.every(Number.isFinite)||Math.abs(p[0])>180||Math.abs(p[1])>90))throw Error("Invalid route geometry.");
    const origin=coordinates[0], points=coordinates.map(p=>localPoint(origin,p));
    const offsets=[0];
    for(let i=1;i<points.length;i++)offsets.push(offsets[i-1]+distance(points[i-1],points[i]));
    if(offsets.at(-1)<=0||!Number.isFinite(offsets.at(-1)))throw Error("Empty walking route.");
    if(route.steps.some((s,i)=>!Number.isInteger(s.index)||s.index<0||s.index>=points.length||typeof s.instruction!=="string"||(i&&s.index<route.steps[i-1].index)))throw Error("Invalid route steps.");
    const destination=route.destination||coordinates.at(-1);
    if(!Array.isArray(destination)||destination.length!==2||!destination.every(Number.isFinite)||Math.abs(destination[0])>180||Math.abs(destination[1])>90)throw Error("Invalid destination coordinates.");
    this.reset();this.route={...route,origin,points,offsets,destinationLocal:localPoint(origin,destination)};this.status="walking";
    return this.update(fix,now);
  }
  pointAt(along){
    const {points,offsets}=this.route;
    for(let i=1;i<points.length;i++){
      if(offsets[i]<along||offsets[i]===offsets[i-1])continue;
      const t=Math.max(0,Math.min(1,(along-offsets[i-1])/(offsets[i]-offsets[i-1])));
      return [points[i-1][0]+t*(points[i][0]-points[i-1][0]),points[i-1][1]+t*(points[i][1]-points[i-1][1])];
    }
    return points.at(-1);
  }
  update(fix,now){
    if(!this.route)return this.status;
    if(!usableFix(fix,now)){this.status="gps_lost";return this.status;}
    if(this.fix&&fix.timestamp<=this.fix.timestamp)return this.status;
    const previous=this.fix;this.fix=fix;
    const {points,offsets}=this.route;
    const p=localPoint(this.route.origin,[fix.lng,fix.lat]);
    // Restrict matches near established progress, including long geometry segments.
    const forward=Math.max(30,Math.min(100,(previous?(fix.timestamp-previous.timestamp)/1000:0)*3+2*fix.accuracy));
    let best=null;
    for(let i=1;i<points.length;i++){
      const start=offsets[i-1],end=offsets[i],len=end-start;
      if(len<=0||end<this.progress-15||start>this.progress+forward)continue;
      const a=points[i-1], b=points[i], dx=b[0]-a[0],dy=b[1]-a[1];
      const t=Math.max(0,Math.min(1,((p[0]-a[0])*dx+(p[1]-a[1])*dy)/(len*len)));
      const along=start+t*len;
      if(along<this.progress-15||along>this.progress+forward)continue;
      const projected=[a[0]+t*dx,a[1]+t*dy], d=distance(p,projected);
      const cross=(dy*(p[0]-projected[0])-dx*(p[1]-projected[1]))/len;
      if(!best||d<best.distance-0.1||(Math.abs(d-best.distance)<=0.1&&Math.abs(along-this.progress)<Math.abs(best.along-this.progress)))best={along,distance:d,cross,projected,segment:i-1,segmentBearing:bearing(a,b),p};
    }
    if(!best||best.distance>Math.max(30,fix.accuracy*1.5)){
      this.offCount++;this.arrivalCount=0;this.status="off_route";
      return this.status;
    }
    this.offCount=0;this.status="walking";this.match=best;
    if(!this.detour)this.progress=Math.max(this.progress,best.along);
    const remaining=offsets.at(-1)-this.progress;
    const routeEnd=remaining<=12&&fix.accuracy<=10&&distance(p,points.at(-1))<=12;
    const near=routeEnd&&distance(p,this.route.destinationLocal)<=20;
    this.arrivalCount=near&&!this.detour?this.arrivalCount+1:0;
    if(this.arrivalCount>=2)this.status="arrived";
    else if(routeEnd&&!near&&!this.detour)this.status="route_end";
    return this.status;
  }
  needsReroute(now){return this.status==="off_route"&&this.offCount>=3&&now-this.lastReroute>=15000;}
  goal(now){
    if(this.status!=="walking"||!usableFix(this.fix,now)||!this.match)return null;
    const {points,offsets,steps}=this.route,{match,fix}=this;
    const along=Math.max(this.progress,match.along), remaining=Math.max(0,offsets.at(-1)-along);
    // Stay on the matched polyline segment. Looking across the next corner
    // would cut the route chord through potentially unobserved ground.
    const segmentEnd=offsets[match.segment+1];
    const projected=this.pointAt(Math.min(along,segmentEnd));
    const target=this.pointAt(Math.min(segmentEnd,along+Math.max(8,Math.min(18,fix.accuracy))));
    // GPS noise inside the reported accuracy radius must not trigger a side correction.
    const from=match.distance>fix.accuracy+3?match.p:projected;
    let targetBearing=distance(from,target)>0.5?bearing(from,target):match.segmentBearing;
    let referenceYaw=match.segmentBearing,turnUncertain=false;
    // A user needs the next heading before walking into the next segment.
    // At a sharp corner, switch only close to its vertex with a usable fix.
    let next=match.segment+2;
    while(next<points.length&&offsets[next]===segmentEnd)next++;
    if(next<points.length){
      const nextBearing=bearing(points[match.segment+1],points[next]);
      const turn=Math.abs(((nextBearing-referenceYaw+540)%360)-180);
      const toCorner=segmentEnd-match.along;
      if(turn>25&&toCorner<=Math.max(3,Math.min(8,fix.accuracy))){
        const vertexDistance=distance(match.p,points[match.segment+1]);
        if(fix.accuracy<=8&&toCorner<=3&&vertexDistance<=Math.max(3,Math.min(6,fix.accuracy+1))){
          targetBearing=referenceYaw=nextBearing;
        }else if(fix.accuracy>8)turnUncertain=true;
      }
    }
    const nextStepIndex=steps.findIndex(s=>offsets[s.index]>along+3);
    const stepIndex=nextStepIndex===-1?steps.length-1:nextStepIndex;
    const step=steps[stepIndex];
    const stepDistance=Math.max(0,offsets[step.index]-along);
    const crossing=steps.some(s=>(crossingText(s.instruction)||/ROUNDABOUT|CROSSWALK/i.test(String(s.type||"")))&&Math.abs(offsets[s.index]-along)<=Math.max(12,fix.accuracy));
    return {bearing:targetBearing,reference_yaw:referenceYaw,cross_track_m:match.cross,accuracy_m:fix.accuracy,
      remaining_m:remaining,progress_m:along,instruction:step.instruction,step_index:stepIndex,step_distance_m:stepDistance,crossing,turn_uncertain:turnUncertain,at_ms:fix.timestamp};
  }
}
if(typeof module!=="undefined")module.exports={GpsNavigator,usableFix,localPoint,crossingText};
