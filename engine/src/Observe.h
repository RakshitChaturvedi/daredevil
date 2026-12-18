#pragma once
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include <algorithm>
namespace observe {
using Ms=long long;
struct Source {Ms seq=-1,tick=-1;};
struct Scalar:Source {int mm=0;bool timeout=false;};
struct Grid:Source {int mm[16]={};}; // -1 is null, never zero
struct Profile {
 const char* id=nullptr;
 int age=-1,skew=-1,lo=0,hi=0,nearMM=0,release=0,change=0,confirm=0,recover=0;
 int baseline=0;
 bool valid()const{
   if(!id||!*id||age<=0||skew<0||lo<=0||hi<=lo||nearMM<lo||release<=nearMM||release>hi||change<=0||confirm<2||recover<2)return false;
   if(baseline<lo||baseline>hi)return false;
   return true;
 }
};
struct Decision {
 const char *state="unknown",*hazard="unknown",*cue="none",*fq="usable",*gq="usable";
 Ms fa=-1,ga=-1;
 int zones[3]={-1,-1,-1};
 int count=0,zeros=0,missing=0,twiceMedian=-1;
 bool beamBlocked=false;
 bool forward=false;int terrain=0;
 char reasons[420]={};
 void add(const char* r){
    char s[48];snprintf(s,sizeof s,"\"%s\"",r);
    if(strstr(reasons,s))return;
    if(*reasons)strcat(reasons,",");
    strcat(reasons,s);
 }
};
// Project the floor ray onto the forward axis. In the Webots mount the
// grid origin is 54 mm behind the floor sensor, pitched down 24 degrees.
// Require vertical extent in a central column, not one isolated return.
inline bool verticalFace(const Grid& g,int floorMM,int limit){
 const int expected=(914*floorMM+500)/1000+54;
 const int tolerance=65; // mm, provisional for this mount
 for(int col=1;col<=2;col++){
   int consecutive=0;
   for(int i=col;i<16;i+=4){
     int x=g.mm[i];
     consecutive=(x>0&&x<=limit&&x>=expected-tolerance&&x<=expected+tolerance)?consecutive+1:0;
     if(consecutive>=2)return true;
   }
 }
 return false;
}
class Engine {
 Ms pf=-1,pg=-1,rf=-1,rg=-1,pt=-1,gt=-1;
 int nearRun=0,farRun=0,clearRun=0,groundClear=0;
 uint16_t lastPlus=0,lastMinus=0;
 int floorRun=0;bool nearLatch=false;int groundLatch=0;
 void resetGround(){groundClear=groundLatch=0;lastPlus=lastMinus=0;}
 public:
 Decision assess(const Scalar& f,const Grid& g,Ms now,const Profile& p,bool pose=false,bool manual=false){
   Decision d;
   const bool fc=f.seq>=0,gc=g.seq>=0,cal=p.valid();
   d.fa=fc&&f.tick>=0&&now>=f.tick?now-f.tick:-1;
   d.ga=gc&&g.tick>=0&&now>=g.tick?now-g.tick:-1;
   int pos[16];bool out=false;
   if(gc)for(int x:g.mm){
      if(x<0)d.missing++;else if(!x)d.zeros++;
      else{pos[d.count++]=x;if(cal&&(x<p.lo||x>p.hi))out=true;}
   }
   if(d.count){std::sort(pos,pos+d.count);d.twiceMedian=pos[(d.count-1)/2]+pos[d.count/2];}
   bool timed=p.age>0 && p.skew>=0;
   bool fs=timed&&d.fa>p.age,gs=timed&&d.ga>p.age;
   bool skewed=timed&&d.fa>=0&&d.ga>=0&&(d.fa-d.ga>p.skew||d.ga-d.fa>p.skew);
   bool timeUnknown=!timed||(fc&&d.fa<0)||(gc&&d.ga<0);
   bool range=fc&&cal&&f.mm>0&&(f.mm<p.lo||f.mm>p.hi);
   bool partial=gc&&d.count>0&&d.count<16;
   d.fq=!fc?"missing":f.timeout?"timeout":fs?"stale":(!f.mm||range)?"suspect":(!timed||d.fa<0)?"unverified":"usable";
   d.gq=!gc?"missing":gs?"stale":!d.count?(d.zeros?"suspect":"missing"):partial?"partial":out?"suspect":(!timed||d.ga<0)?"unverified":"usable";
   if(manual)d.add("manual_stop");
   if(!fc||!gc||(gc&&d.missing==16))d.add("missing_data");
   if(fc&&f.timeout)d.add("timeout");
   if((fc&&!f.mm)||d.zeros)d.add("zero_range");
   if(fs||gs||skewed)d.add("stale_input");
   if(timeUnknown)d.add("time_unknown");
   if(partial)d.add("partial_grid");
   if(!cal||!pose||range||out)d.add("uncalibrated");
   bool hard=!fc||!gc||!d.count||f.timeout||!f.mm||fs||gs||skewed||range||out;
   bool okF=cal&&pose&&!strcmp(d.fq,"usable")&&!manual;
   bool okG=cal&&!strcmp(d.gq,"usable")&&!manual;
   if((pt>=0 && f.tick-pt>p.age)||(gt>=0 && g.tick-gt>p.age))clearRun=0;
   // Sensor order is scalar floor, then forward grid. Columns in driver order.
   for(int i=0;gc&&i<16;i++){
     int k=i%4==0?0:i%4==3?2:1;
     if(g.mm[i]>0&&(d.zones[k]<0||g.mm[i]<d.zones[k]))d.zones[k]=g.mm[i];
   }
   if(!okG || skewed || (gt>=0 && g.tick-gt>p.age)){nearRun=farRun=0;nearLatch=false;}
   if(!okF || skewed || (pt>=0 && f.tick-pt>p.age)){resetGround();floorRun=0;}
   if(okG&&!skewed&&pg!=g.seq){
     pg=g.seq;gt=g.tick;
     nearRun=pos[0]<=p.nearMM?std::min(nearRun+1,p.confirm):0;
     farRun=pos[0]>=p.release?std::min(farRun+1,p.recover):0;
     if(nearRun>=p.confirm)nearLatch=true;
     if(farRun>=p.recover)nearLatch=false;
   }
   if(okF&&pose&&!skewed&&pf!=f.seq){
     pf=f.seq;pt=f.tick;
     int delta=f.mm-p.baseline;
     lastPlus=delta>=p.change;lastMinus=delta<=-p.change;
     int sign=lastPlus?1:lastMinus?-1:0;
     floorRun=sign*std::min(p.confirm,1+std::max(0,sign*floorRun));
     if(sign&&sign*floorRun>=p.confirm)groundLatch=sign;
     groundClear=sign?0:std::min(groundClear+1,p.recover);
     if(groundClear>=p.recover)groundLatch=0;
   }
   d.forward=nearLatch&&okG;d.terrain=okF?groundLatch:0;
   // Keep the terrain latch intact. Only refine the warning, never release drive.
   d.beamBlocked=okF&&okG&&!skewed&&d.terrain<=0&&f.mm<=p.baseline-p.change&&verticalFace(g,f.mm,p.nearMM);
   if(d.beamBlocked)d.add("vertical_face");
   if(d.forward||nearRun)d.add("near_target");
   if(lastPlus||lastMinus||d.terrain)d.add("floor_change");
   bool quiet=okF&&okG&&!hard&&!partial&&!nearRun&&!d.forward&&!d.terrain&&!lastPlus&&!lastMinus&&pos[0]>=p.release;
   if(!quiet){clearRun=0;rf=f.seq;rg=g.seq;}
   else if(rf!=f.seq&&rg!=g.seq){rf=f.seq;rg=g.seq;clearRun=std::min(p.recover,clearRun+1);}
   if(manual){*this=Engine();return d;}
   if(hard||(partial&&cal&&!timeUnknown)){d.state="degraded";d.cue="sensor_fault";}
   else if(timeUnknown||!cal||!pose)return d;
   else if(d.beamBlocked){d.state="hazard";d.hazard="forward_obstacle";d.cue="obstacle";}
   else if(d.terrain||d.forward){
     d.state="hazard";d.hazard=d.terrain>0?"possible_drop":d.terrain<0?"possible_step":"forward_obstacle";
     d.cue=d.terrain?"ground_warning":"obstacle";
   }else if(clearRun>=p.recover){d.state="nominal";d.hazard="none";d.add("clear_window");}
   else if(nearRun||lastPlus||lastMinus){d.state="caution";}
   else d.add("recovery_pending");
   return d;
 }
};
inline const char* num(Ms x,char *buf){if(x<0)return "null";snprintf(buf,24,"%lld",x);return buf;}
inline int encode(char* buf,int capacity,const Decision& d,const Scalar& f,const Grid& g,
 const char* device,const char* session,Ms seq,Ms tick,const char* mode,const Profile& p){
 char z[4][24],t[24],fs[24],gs[24],fa[24],ga[24],mm[24],median[32];
 if(d.twiceMedian<0)strcpy(median,"null");else snprintf(median,sizeof median,"%d.%d",d.twiceMedian/2,(d.twiceMedian%2)*5);
 const char* cal=p.valid()?p.id:nullptr;
 return snprintf(buf,capacity,
 "{\"schema\":2,\"kind\":\"decision\",\"mode\":\"%s\",\"device\":\"%s\",\"session\":\"%s\",\"seq\":%lld,\"utc\":null,\"tick_ms\":%s,\"policy\":\"observe-front-2\",\"calibration\":%s%s%s,"
 "\"inputs\":{\"floor\":{\"seq\":%s,\"age_ms\":%s,\"quality\":\"%s\"},\"front\":{\"seq\":%s,\"age_ms\":%s,\"quality\":\"%s\"}},"
 "\"features\":{\"sector_min_mm\":[%s,%s,%s],\"baseline_mm\":%s,\"floor_mm\":%s,\"front_positive\":%d,\"front_median_mm\":%s},"
 "\"assessment\":{\"state\":\"%s\",\"hazard\":\"%s\",\"reasons\":[%s]},"
 "\"intent\":{\"motor\":\"STOP\",\"pulse_ms\":0,\"feedback\":\"%s\"},\"expires_ms\":0}",
 mode,device,session,seq,num(tick,t),cal?"\"":"",cal?cal:"null",cal?"\"":"",
 num(f.seq,fs),num(d.fa,fa),d.fq,num(g.seq,gs),num(d.ga,ga),d.gq,num(d.zones[0],z[0]),num(d.zones[1],z[1]),num(d.zones[2],z[2]),num(cal?p.baseline:-1,z[3]),num(f.seq<0?-1:f.mm,mm),
 d.count,median,d.state,d.hazard,d.reasons,d.cue);
}
}

