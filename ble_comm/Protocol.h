#pragma once
#include "../sensor_fusion/Fusion.h"
namespace bridge {
using namespace fusion;
inline uint16_t crc(const uint8_t* b,int n){
 uint16_t c=65535;
 while(n--){c^=uint16_t(*b++)<<8;for(int i=0;i<8;i++)c=(c&32768)?(c<<1)^0x1021:c<<1;}
 return c;
}
inline void put(uint8_t* b,uint32_t x,int n=2){while(n--){*b++=x&255;x>>=8;}}
inline uint32_t get(const uint8_t* b,int n=2){uint32_t x=0;while(n--)x=(x<<8)|b[n];return x;}
struct Link {
 uint32_t session=0;uint16_t seq=0;
 Ms issued=-1,beat=-1;
 bool used=true,stop=false;
 void start(uint32_t id){*this=Link();session=id;}
 bool live(Ms now)const{return !stop&&beat>=0&&beat<=now&&now-beat<=500;}
 void emit(uint8_t* b,Ms now,const System& sys,int floor,int sonar,bool armed){
   issued=now;used=false;
   b[0]=1;put(b+1,session,4);put(b+5,++seq);b[7]=sys.alert;
   auto mm=[](int v){return v>0&&v<=4000?v:0;};
   put(b+8,mm(sys.pipe.r.left));put(b+10,mm(sys.pipe.r.right));put(b+12,mm(floor));put(b+14,mm(sonar));
   b[16]=uint8_t(sys.pipe.permit.at(now));b[17]=armed|(live(now)<<1);
   put(b+18,crc(b,18));
 }
 // 0 reject, 1 heartbeat, 2 stop. A stop remains valid after a newer notification.
 int receive(const uint8_t* b,size_t n,Ms now){
   if(n!=10||b[0]!=1||!session||get(b+1,4)!=session||crc(b,8)!=get(b+8))return 0;
   if(b[7]==1){stop=true;return 2;}
   if(b[7]||stop||used||issued<0||now<issued||now-issued>180||get(b+5)!=seq)return 0;
   used=true;beat=now;return 1;
 }
};
}
