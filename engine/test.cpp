#include "src/Observe.h"
#include <cassert>
#include <iostream>
using namespace observe;
int main(){
 Engine e; Profile p; Scalar f; Grid g; Ms t=0;
 for(int &x:g.mm)x=1600;
 auto check=[&](int floor,int edge,const char *state,const char *haz="unknown",bool repeat=false,bool manual=false){
   if(!repeat){t+=400;f.tick=g.tick=t;f.seq=t;g.seq=t+1;}
   f.mm=floor;g.mm[0]=edge;
   auto d=e.assess(f,g,t,p,p.valid(),manual);
   char buf[1536];
   int n=encode(buf,sizeof buf,d,f,g,"test","fixture",t+2,t,"bench",p);
   assert(n>0&&n<1536);
   std::cout<<buf<<std::endl;
   assert(!strcmp(state,d.state)&&!strcmp(haz,d.hazard));
 };
 check(1100,1600,"unknown");
 p.id="test";p.age=550;p.skew=150;p.lo=1;p.hi=4000;p.nearMM=900;p.release=1100;p.change=150;p.confirm=2;p.recover=3;p.baseline=1100;
 check(1100,1600,"unknown");check(1100,1600,"unknown");check(1100,1600,"nominal","none");
 check(1100,600,"caution");check(1100,600,"caution","unknown",true);
 check(1100,600,"hazard","forward_obstacle");
 check(1350,600,"hazard","forward_obstacle");check(1350,600,"hazard","possible_drop");
 check(1100,-1,"degraded");check(0,1500,"degraded");
 check(900,1500,"caution");check(900,1500,"hazard","possible_step");
 f.timeout=true;check(1100,1500,"degraded");f.timeout=false;
 t+=700;check(1100,1500,"degraded","unknown",true);
 check(1100,1500,"unknown","unknown",false,true);
}
