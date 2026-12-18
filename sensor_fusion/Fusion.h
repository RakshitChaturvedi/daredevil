#pragma once
#include "../safety_supervisor/Supervisor.h"
namespace fusion {
using namespace lateral;
enum Alert {UNKNOWN,CLEAR,OBSTACLE,DROP,RISE,FAULT,SONAR_ONLY,CONFLICT,STOPPED,CAUTION};
struct System {
 Pipeline pipe;
 Ms last=-1;
 Alert alert=UNKNOWN;
 int nearest=0;
 void run(Ms now,const Scalar& f,const Grid& g,const Scalar& sonar,Profile p,Interlocks in){
   pipe.run(now,f,g,p,in);
   auto& d=pipe.d;
   auto& a=pipe.permit;
   auto reject=[&](Alert why,const char* label){
     alert=why;a=Permit();a.reason=label;pipe.planner.reset();
   };
   bool bad=sonar.timeout||sonar.seq<=last||sonar.tick<0||now<sonar.tick||
     now-sonar.tick>160||std::abs(sonar.tick-g.tick)>60||std::abs(sonar.tick-f.tick)>60||
     sonar.mm<20||sonar.mm>4000;
   if(sonar.seq>last)last=sonar.seq;
   int front=std::min(pipe.r.left,pipe.r.right);
   nearest=bad||front<1?0:std::min(front,sonar.mm);
   if(in.stop||in.stall||!in.link||!strcmp(a.reason,"locked")||!strcmp(a.reason,"watchdog"))return reject(STOPPED,"interlock");
   if(!in.pose||!p.valid())return reject(UNKNOWN,"uncalibrated");
   if(f.seq<0||f.timeout||f.mm<1||f.mm>2000||now<f.tick||now-f.tick>160)return reject(FAULT,"floor_fault");
   int delta=f.mm-p.baseline;
   // Same hard stop as a rise. A drop always takes precedence.
   if(d.beamBlocked && d.terrain<=0 && delta<=-p.change)
     return reject(OBSTACLE,"vertical_face");
   if(std::abs(delta)>=p.change||d.terrain)
     return reject((std::abs(delta)>=p.change?delta:d.terrain)>0?DROP:RISE,"ground");
   if(bad||strcmp(d.gq,"usable")||strcmp(d.fq,"usable")||!strcmp(d.state,"degraded")||!strcmp(a.reason,"freshness"))
     return reject(FAULT,bad?"sonar_fault":"tof_fault");
   if(sonar.mm<=p.nearMM&&front>p.nearMM)return reject(SONAR_ONLY,"sonar_only");
   if(nearest<350)return reject(OBSTACLE,"too_close");
   if(nearest<=p.nearMM&&std::abs(front-sonar.mm)>600)return reject(CONFLICT,"disagreement");
   if(a.duty)a.until=std::min(a.until,sonar.tick+160);
   alert=d.forward||nearest<=p.nearMM?OBSTACLE:!strcmp(d.state,"nominal")?CLEAR:CAUTION;
 }
};
}
