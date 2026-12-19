#include "../safety_supervisor/Supervisor.h"
#include "../steering_controller/AngleSteering.h"
#include <cassert>
#include <iostream>
using namespace lateral;

// A synthetic box, with the grid already in the user's left-to-right order.
// This fixture exercises the actual planner and supervisor without any GPIO.
static int boxTrial(int left,int middleLeft,int middleRight,int right,int period=128){
 Pipeline pipe;
 Interlocks in;
 in.armed=in.pose=true;
 Scalar floor;
 floor.mm=1100;
 Grid grid;
 const int columns[]={left,middleLeft,middleRight,right};
 for(int i=0;i<16;i++)grid.mm[i]=columns[i%4];
 for(int i=0;i<4;i++){
   const int t=i*period;
   floor.tick=grid.tick=t;
   floor.seq=grid.seq=i;
   pipe.run(t,floor,grid,bench(floor.mm),in);
   if(i==0)assert(!pipe.permit.duty);
   assert(pipe.permit.at(t+160)==0);
 }
 return pipe.permit.at(3*period);
}

static void angleTrials(){
 AngleSteering steer;
 const Permit right{32,260,"permit"}, left{-32,260,"permit"};
 assert(!steer.request(1,150,100,{}));
 assert(steer.request(1,150,100,{0,100,true}));
 assert(!steer.update(100,{0,100,true},right,true,true).duty);
 steer.markStopSpoken(2);
 assert(!steer.update(105,{0,100,true},right,true,true).duty);
 steer.markStopSpoken(1);
 assert(!steer.update(110,{0,100,true},right,true,false).duty);
 const auto start=steer.update(115,{0,110,true},right,true,true);
 assert(start.at(115)==30&&start.at(210)==0);
 assert(steer.update(130,{115,130,true},right,true,true).duty==10);
 const auto stop=steer.update(140,{132,140,true},right,true,true);
 assert(!stop.duty&&!std::strcmp(stop.reason,"angle_reached"));
 assert(!steer.request(1,150,150,{0,150,true}));
 assert(steer.request(2,-250,150,{132,150,true}));
 steer.markStopSpoken(2);
 assert(steer.update(155,{132,150,true},left,true,true).duty==-32);
 assert(!steer.update(156,{132,150,true},left,false,true).duty);
 assert(!steer.update(157,{132,157,true},left,true,true).duty);
 assert(steer.request(3,-180,160,{0,160,true}));
 steer.markStopSpoken(3);
 assert(!steer.update(170,{0,170,true},right,true,true).duty);
 assert(steer.request(4,180,175,{0,175,true}));
 steer.markStopSpoken(4);
 assert(!steer.update(300,{0,175,true},{32,420,"permit"},true,true).duty);
}

static void supervisedTurnTrial(){
 Pipeline pipe;
 AngleSteering steer;
 Interlocks interlocks;
 interlocks.armed=interlocks.pose=true;
 Scalar floor;
 floor.mm=1100;
 Grid grid;
 for(int i=0;i<16;i++)grid.mm[i]=i%4<2?800:2000;
 int position=0;
 bool reached=false;
 assert(steer.request(1,250,0,{0,0,true}));
 for(int i=0;i<=10&&!reached;i++){
   const Ms now=i*128;
   floor.tick=grid.tick=now;
   floor.seq=grid.seq=i;
   pipe.run(now,floor,grid,bench(1100),interlocks);
   if(i==2)steer.markStopSpoken(1);
   const auto permit=steer.update(now,{position,now,true},pipe.permit,true,true);
   assert(permit.duty>=0);
   if(i<2)assert(!permit.duty);
   reached=!std::strcmp(permit.reason,"angle_reached");
   // Test fixture response only. Real movement must come from wheel feedback.
   position+=3*permit.duty;
 }
 assert(reached&&std::abs(position-250)<=20);
}

int main(){
 angleTrials();
 supervisedTurnTrial();
 assert(boxTrial(300,300,2000,2000)==0);  // too close even with a clear side
 assert(boxTrial(800,800,2000,2000)>0);   // box left, steer right
 assert(boxTrial(2000,2000,800,800)<0);   // box right, steer left
 assert(boxTrial(2000,800,800,2000)==0);  // neither half is open
 assert(boxTrial(-1,-1,800,800)==0);      // missing data is not clearance
 assert(boxTrial(800,800,2000,2000,801)==0); // slow USB bench stream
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
