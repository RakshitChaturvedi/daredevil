#pragma once
#include <BLEDevice.h>
#include <BLE2902.h>
#include <BLESecurity.h>
#include "Protocol.h"
namespace radio {
using namespace bridge;
static Link peer;
static portMUX_TYPE lock=portMUX_INITIALIZER_UNLOCKED;
static BLECharacteristic* tx;
static bool connected=false;
static const char* service="bf081100-5aaa-4911-a231-8885a4115210";
class ClientEvents: public BLEServerCallbacks {
 void onConnect(BLEServer*) override{
   uint32_t id=esp_random()|1;
   portENTER_CRITICAL(&lock);peer.start(id);connected=true;portEXIT_CRITICAL(&lock);
 }
 void onDisconnect(BLEServer* s) override{
   portENTER_CRITICAL(&lock);peer.start(0);connected=false;portEXIT_CRITICAL(&lock);
   drive::cut();s->startAdvertising();
 }
};
class Commands:public BLECharacteristicCallbacks {
 void onWrite(BLECharacteristic* c) override{
   auto v=c->getValue();
   portENTER_CRITICAL(&lock);
   int action=peer.receive((const uint8_t*)v.data(),v.size(),drive::clockMs());
   portEXIT_CRITICAL(&lock);
   if(action==2)drive::cut();
   if(action==1)drive::command('H',false);
 }
};
static bool live(){
 portENTER_CRITICAL(&lock);bool ok=connected&&peer.live(drive::clockMs());portEXIT_CRITICAL(&lock);return ok;
}
static void init(){
 BLEDevice::init("Sarathi-S3");
 BLEDevice::setEncryptionLevel(ESP_BLE_SEC_ENCRYPT_MITM);
 auto sec=new BLESecurity();
 uint32_t pin=100000+esp_random()%900000;
 sec->setStaticPIN(pin);sec->setAuthenticationMode(ESP_LE_AUTH_REQ_SC_MITM_BOND);
 Serial.printf("Pairing PIN %06u\n",unsigned(pin));
 auto server=BLEDevice::createServer();server->setCallbacks(new ClientEvents());
 auto svc=server->createService(service);
 tx=svc->createCharacteristic("bf081101-5aaa-4911-a231-8885a4115210",BLECharacteristic::PROPERTY_NOTIFY);
 auto cccd=new BLE2902();
 cccd->setAccessPermissions(ESP_GATT_PERM_READ_ENC_MITM|ESP_GATT_PERM_WRITE_ENC_MITM);
 tx->addDescriptor(cccd);
 auto rx=svc->createCharacteristic("bf081102-5aaa-4911-a231-8885a4115210",BLECharacteristic::PROPERTY_WRITE);
 rx->setAccessPermissions(ESP_GATT_PERM_WRITE_ENC_MITM);
 rx->setCallbacks(new Commands());svc->start();
 auto adv=BLEDevice::getAdvertising();adv->addServiceUUID(service);adv->setScanResponse(true);adv->start();
}
static void publish(const fusion::System& sys,int floor,int sonar,bool armed){
 uint8_t buf[20];
 portENTER_CRITICAL(&lock);
 bool send=connected;
 if(send)peer.emit(buf,drive::clockMs(),sys,floor,sonar,armed);
 portEXIT_CRITICAL(&lock);
 if(send){tx->setValue(buf,sizeof buf);tx->notify();}
}
}
