#pragma once
#include <BLEDevice.h>
#include "Observe.h"

namespace observation_ble {
static constexpr char service[]="bf081120-5aaa-4911-a231-8885a4115210";
static constexpr char characteristic[]="bf081121-5aaa-4911-a231-8885a4115210";
static BLECharacteristic* data=nullptr;
static uint32_t boot=0;
class Events:public BLEServerCallbacks {
 void onDisconnect(BLEServer* server) override {server->startAdvertising();}
};
static void init(){
 boot=esp_random()|1;
 BLEDevice::init("Sarathi-Sensors");
 auto server=BLEDevice::createServer();server->setCallbacks(new Events());
 auto svc=server->createService(service);
 data=svc->createCharacteristic(characteristic,BLECharacteristic::PROPERTY_READ);
 svc->start();auto adv=BLEDevice::getAdvertising();adv->addServiceUUID(service);adv->setScanResponse(true);adv->start();
}
static void put16(uint8_t* b,uint16_t v){b[0]=v;b[1]=v>>8;}
static void put32(uint8_t* b,uint32_t v){for(int i=0;i<4;++i)b[i]=v>>(8*i);}
static void publish(const observe::Scalar& f,const observe::Grid& g){
 if(!data)return;
 uint8_t b[56]={};
 if(f.seq>=0&&g.seq>=0){
  b[0]=2;b[1]=f.timeout?1:0;
  put32(b+2,boot);put32(b+6,uint32_t(f.seq));put32(b+10,uint32_t(g.seq));
  put32(b+14,uint32_t(f.tick));put32(b+18,uint32_t(g.tick));put16(b+22,uint16_t(f.mm));
  for(int i=0;i<16;++i)put16(b+24+2*i,g.mm[i]<0?65535:uint16_t(g.mm[i]));
 }
 data->setValue(b,sizeof b);
}
}
