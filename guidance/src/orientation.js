"use strict";

const wrapHeading=angle=>((angle%360)+360)%360;
const headingDelta=(target,current)=>wrapHeading(target-current+180)-180;

function cameraOrientation({alpha,beta,gamma}){
  if(![alpha,beta,gamma].every(Number.isFinite))return null;
  const [a,b,g]=[alpha,beta,gamma].map(value=>value*Math.PI/180);
  // Project the rear camera axis (-Z) from device coordinates onto the floor.
  const x=-Math.cos(a)*Math.sin(g)-Math.sin(a)*Math.sin(b)*Math.cos(g);
  const y=-Math.sin(a)*Math.sin(g)+Math.cos(a)*Math.sin(b)*Math.cos(g);
  const z=-Math.cos(b)*Math.cos(g);
  if(Math.hypot(x,y)<0.35)return null;
  return {
    yaw:wrapHeading(Math.atan2(x,y)*180/Math.PI),
    pitch:Math.atan2(z,Math.hypot(x,y))*180/Math.PI
  };
}

function turnReached(progress,goal){
  return Math.sign(goal)*progress>=Math.abs(goal)-3;
}

function mayCueAfterTurn(completed,degrees,evidence){
  if(!completed)return true;
  if(!evidence||evidence.cameraAt<=completed.finishedAt)return false;
  if(Math.sign(degrees)!==Math.sign(completed.degrees))return true;
  // Two comparable columns must change materially before repeating a turn.
  // A dropped return alone is not evidence that an obstacle moved.
  return evidence.columns.filter((range,i)=>{
    const old=completed.columns[i];
    return Number.isFinite(old)&&Number.isFinite(range)&&Math.abs(old-range)>=250;
  }).length>=2;
}

if(typeof module!=="undefined")module.exports={cameraOrientation,headingDelta,turnReached,mayCueAfterTurn};
