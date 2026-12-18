#include "../safety_supervisor/Supervisor.h"
#include <iostream>
using namespace lateral;
int main(){
 Pipeline pipe;Ms t;int k,flags;Scalar f; Grid g;Profile p;
 while(std::cin>>k>>t>>flags>>f.mm){
   for(int& x:g.mm)std::cin>>x;
   if(k==0){pipe=Pipeline();p=bench(f.mm);}
   f.seq=g.seq=k;f.tick=g.tick=t;
   Interlocks in;in.armed=in.pose=true;in.stop=flags&1;in.stall=flags&2;in.link=!(flags&4);
   if(flags&8)g.tick-=200;
   if(flags&16)g.mm[2]=-1;
   if(flags&32)t+=300;
   pipe.run(t,f,g,p,in);
   auto a=pipe.permit;
   std::cout<<pipe.d.hazard<<","<<pipe.r.left<<","<<pipe.r.right<<","<<pipe.r.duty<<","<<a.reason<<","<<a.at(t)<<","<<a.at(t+160)<<std::endl;
 }
}
