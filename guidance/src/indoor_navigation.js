"use strict";
class IndoorPlan {
  constructor(){this.start=null;this.destination=null;}
  setPoint(kind,x,y){
    if(!["start","destination"].includes(kind)||![x,y].every(Number.isFinite)||x<0||x>6||y<0||y>6)return false;
    this[kind]={x:Math.round(x*2)/2,y:Math.round(y*2)/2};return true;
  }
  recordWalk(x,y){
    const length=Math.hypot(x,y);
    if(!Number.isFinite(length)||length<.5||length>5.5)return false;
    this.start={x:3,y:5.75};this.destination={x:3,y:5.75-length};return true;
  }
  get length(){return this.start&&this.destination?Math.hypot(this.destination.x-this.start.x,this.destination.y-this.start.y):0;}
  position(x,y){
    const length=this.length;if(!length)return null;
    const dx=(this.destination.x-this.start.x)/length,dy=(this.destination.y-this.start.y)/length;
    // Grid y increases downward; right-positive route x is perpendicular.
    return {x:this.start.x+dx*y-dy*x,y:this.start.y+dy*y+dx*x};
  }
}
if(typeof module!=="undefined")module.exports={IndoorPlan};
