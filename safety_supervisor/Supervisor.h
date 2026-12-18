#pragma once
#include "../steering_controller/Steering.h"
namespace lateral {
struct Interlocks {
 bool armed=false,stop=false,stall=false,link=true,pose=false;
};
struct Permit {
 int duty=0; Ms until=0;const char* reason="inactive";
 int at(Ms now)const{return now>=until-160&&now<until?duty:0;}
};
class Supervisor {
 bool latched=false;
 Ms last=-1,reverseAfter=0,fs=-1,gs=-1;
 int direction=0;
 public:
 Permit check(Ms now,const Scalar& f,const Grid& g,const Decision& d,const Profile& p,
              const Request& r,Interlocks in){
   Permit out;
   auto deny=[&](const char* reason){out.reason=reason;return out;};
   if(in.stop||in.stall||!in.link)latched=true;
   if(latched)return deny("locked");
   if(!in.armed)return deny("disarmed");
   if(!in.pose||!p.valid())return deny("calibration");
   if(last>=0&&(now<last||now-last>240)){latched=true;return deny("watchdog");}
   last=now;
   if(f.seq<=fs||g.seq<=gs||f.tick<0||g.tick<0||now<f.tick||now<g.tick||
      now-f.tick>160||now-g.tick>160||std::abs(f.tick-g.tick)>60)return deny("freshness");
   fs=f.seq;gs=g.seq;
   if(f.timeout||f.mm<1||f.mm>2000||std::abs(f.mm-p.baseline)>=p.change||d.terrain)return deny("ground");
   int nearest=4000;
   for(int i=0;i<16;i++){
     int x=g.mm[i];
     if(x<1||x>4000)return deny("grid");
     nearest=std::min(nearest,x);
     if(r.duty&&((i%4<2)==(r.duty<0))&&x<1500)return deny("blocked_side");
   }
   if(nearest<350)return deny("too_close");
   if(strcmp(d.state,"hazard")||strcmp(d.hazard,"forward_obstacle")||!d.forward)return deny("no_target");
   if(!r.duty)return deny("no_gap_or_neutral");
   if(r.duty>64||r.duty< -64)return deny("limit");
   int sign=r.duty<0?-1:1;
   if(sign!=direction&&now<reverseAfter)return deny("reversal");
   direction=sign;reverseAfter=now+256;
   out.duty=r.duty;out.until=std::min(f.tick,g.tick)+160;out.reason="permit";
   return out;
 }
};
struct Pipeline {
 Engine model; Steering planner; Supervisor safety;
 Decision d;Request r;Permit permit;
 void run(Ms now,Scalar f,Grid g,Profile p,Interlocks in){
   d=model.assess(f,g,now,p,in.pose,in.stop);
   r=planner.plan(g,p,d);
   permit=safety.check(now,f,g,d,p,r,in);
   if(!permit.duty)planner.reset();
 }
};
}
