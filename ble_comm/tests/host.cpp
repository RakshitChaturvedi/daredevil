#include "../Protocol.h"
#include <chrono>
#include <iostream>
#include <iomanip>
#include <cassert>
#include <vector>
using namespace bridge;
int main(){
 System sys;Link link;link.start(123);
 Grid g;Scalar floor,sonar;Interlocks in;in.pose=in.armed=true;
 Ms prevFloor=-1,prevGrid=-1,prevEcho=-1;
 Ms now;int i,flags;std::string cmd;
 auto p=bench(1106);
 while(std::cin>>cmd){
   if(cmd=="ack"){
     std::string hex;std::cin>>now>>hex;std::vector<unsigned char> v;
     for(size_t j=0;j+1<hex.size();j+=2)v.push_back(std::stoi(hex.substr(j,2),nullptr,16));
     std::cout<<link.receive(v.data(),v.size(),now)<<" "<<link.live(now)<<std::endl;continue;
   }
   std::cin>>i>>now>>flags>>floor.mm>>sonar.mm;
   for(int& x:g.mm)std::cin>>x;
   if(i==0){prevFloor=prevGrid=prevEcho=-1;sys=System();link.start(123);}
   floor.seq=g.seq=sonar.seq=i;floor.tick=g.tick=sonar.tick=now;
   in.stop=(flags&1)||link.stop;in.stall=flags&2;in.link=!(flags&4);
   if(flags&8)g.tick-=200;
   if(flags&16)g.mm[2]=-1;
   if(flags&32)now+=300;
   if(flags&64)sonar.tick-=200;
   if(flags&128)sonar.seq=prevEcho;else prevEcho=sonar.seq;
   if(flags&256)in.link=link.live(now);
   if(flags&512)floor.tick-=200;
   if(flags&1024)sonar.tick-=61;
   in.armed=!(flags&2048);in.pose=!(flags&4096);
   if(flags&8192)floor.seq=prevFloor;else prevFloor=floor.seq;
   if(flags&16384)g.seq=prevGrid;else prevGrid=g.seq;
   uint8_t b[20];
   auto t=std::chrono::steady_clock::now();
   sys.run(now,floor,g,sonar,p,in);
   link.emit(b,now,sys,floor.mm,sonar.mm,in.armed);
   auto ns=std::chrono::duration_cast<std::chrono::nanoseconds>(std::chrono::steady_clock::now()-t).count();
   auto& q=sys.pipe;
   if(cmd=="web"){
     std::cout<<int(sys.alert)<<","<<q.r.left<<","<<q.r.right<<","<<q.r.duty<<","<<q.permit.reason<<","<<q.permit.at(now)<<","<<q.permit.at(now+160)<<std::endl;
   }else{
     for(auto x:b)std::cout<<std::hex<<std::setfill('0')<<std::setw(2)<<int(x);
     std::cout<<std::dec<<" "<<ns<<" "<<q.permit.reason;
     if(cmd=="sim")std::cout<<" "<<q.r.duty<<" "<<q.permit.at(now+160);
     std::cout<<std::endl;
   }
 }
}
