#pragma once
#include "../engine/src/Observe.h"
#include <cstdlib>
namespace lateral {
using namespace observe;
inline Profile bench(int flat){
 Profile p;p.id="lateral-fixture";p.age=160;p.skew=60;p.lo=1;p.hi=4000;
 p.nearMM=1050;p.release=1250;p.change=150;p.confirm=2;p.recover=3;p.baseline=flat;
 return p;
}
// Columns ordered from the user's left to right. Negative duty moves left.
struct Request {int duty=0,left=0,right=0;};
class Steering {
 int previous=0;
 public:
 void reset(){previous=0;}
 Request plan(const Grid& grid,const Profile& p,const Decision& d){
   Request r;
   int col[4]={4000,4000,4000,4000};
   for(int i=0;i<16;i++)col[i%4]=std::min(col[i%4],grid.mm[i]);
   r.left=std::min(col[0],col[1]);r.right=std::min(col[2],col[3]);
   int closest=std::min(r.left,r.right);
   if(!d.forward||closest>=p.release||std::max(r.left,r.right)<1500||
      std::abs(r.left-r.right)<300){reset();return r;}
   int sign=r.left>r.right?-1:1;
   if(previous*sign<0){reset();return r;}
   int target=sign*std::min(64,(p.release-closest)/6);
   previous+=std::max(-12,std::min(12,target-previous));
   r.duty=previous;return r;
 }
};
}
