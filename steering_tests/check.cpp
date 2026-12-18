#include "../safety_supervisor/Supervisor.h"
#include <cassert>
#include <iostream>
using namespace lateral;
int main(){
 Pipeline c; Grid g; Scalar f; auto p=bench(1106); Interlocks in;
 in.armed=in.pose=true;
 for(int i=0;i<16;i++)g.mm[i]=i%4<2?800:2000;
 f.mm=1106;
 auto tick=[&](int t){
   f.tick=g.tick=f.seq=g.seq=t;
   c.run(t,f,g,p,in);return c.permit;
 };
 assert(!tick(0).duty);
 auto a=tick(128);
 assert(a.duty==12&&a.at(287)==12&&a.at(288)==0);
 assert(!c.safety.check(130,f,g,c.d,p,c.r,in).duty);
 auto deny=[&](int duty){
   Supervisor s; Request req;req.duty=duty;
   return !s.check(130,f,g,c.d,p,req,in).duty;
 };
 assert(deny(-12)&&deny(65)&&!deny(12));
 in.armed=false;assert(deny(12));in.armed=true;
 in.pose=false;assert(deny(12));in.pose=true;
 f.timeout=true;assert(deny(12));f.timeout=false;
 f.tick=50;assert(deny(12));f.tick=128;
 g.mm[8]=0;assert(deny(12));g.mm[8]=800;
 f.mm=1256;assert(deny(12));f.mm=1106;
 in.stop=true;assert(!tick(256).duty);
 in.stop=false;assert(!tick(384).duty);
 std::cout<<"Supervisor assertions passed\n";
}
