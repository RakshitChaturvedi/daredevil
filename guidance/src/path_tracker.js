"use strict";
// Experimental pedestrian dead reckoning. A calibrated step length and the
// mounted phone heading estimate translation; acceleration alone is not position.
class PathTracker {
  constructor(){this.reset();}
  reset(){this.active=false;this.valid=false;this.x=0;this.y=0;this.steps=0;this.lastMotion=null;this.lastStep=-Infinity;this.peak=false;this.gravity=null;this.uncertainty=0.1;}
  start(yaw,stride,time){
    this.reset();
    if(!Number.isFinite(yaw)||!Number.isFinite(stride)||stride<0.25||stride>1.2)return false;
    this.active=this.valid=true;this.reference=yaw;this.stride=stride;this.lastMotion=time;
    return true;
  }
  ingest(acceleration,yaw,time){
    if(!this.active||!this.valid)return;
    if(!acceleration||![acceleration.x,acceleration.y,acceleration.z,yaw,time].every(Number.isFinite)||time-this.lastMotion>500){this.valid=false;return;}
    if(time<=this.lastMotion)return;
    this.lastMotion=time;
    const magnitude=Math.hypot(acceleration.x,acceleration.y,acceleration.z);
    if(this.gravity===null)this.gravity=magnitude;
    this.gravity+=0.04*(magnitude-this.gravity);
    const signal=magnitude-this.gravity;
    if(signal>1.25&&time-this.lastStep>=300)this.peak=true;
    if(this.peak&&signal<0.15){
      this.peak=false;this.lastStep=time;
      const radians=(yaw-this.reference)*Math.PI/180;
      this.x+=this.stride*Math.sin(radians);this.y+=this.stride*Math.cos(radians);
      this.steps++;this.uncertainty+=0.025+0.03*this.stride;
    }
  }
  snapshot(time,stamp){
    if(!this.active||!this.valid||time-this.lastMotion>500)return {valid:false};
    return {valid:true,at_ms:stamp,x_m:this.x,y_m:this.y,reference_yaw:this.reference,uncertainty_m:this.uncertainty};
  }
}
if(typeof module!=="undefined")module.exports={PathTracker};
