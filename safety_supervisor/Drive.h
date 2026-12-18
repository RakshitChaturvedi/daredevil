#pragma once
#include <Arduino.h>
#include <esp_timer.h>
#include <esp_task_wdt.h>
#include "Supervisor.h"
namespace drive {
using namespace lateral;
static portMUX_TYPE mux=portMUX_INITIALIZER_UNLOCKED;
static Permit current;
static bool tripped=false,armed=false;
static Ms beat=-1;
static int applied=0;
static Ms clockMs(){return esp_timer_get_time()/1000;}
static void cut(){
 portENTER_CRITICAL(&mux);
 tripped=true;armed=false;current=Permit();
 portEXIT_CRITICAL(&mux);
}
static void worker(void*){
 if(esp_task_wdt_add(nullptr)!=ESP_OK){cut();vTaskDelete(nullptr);return;}
 for(;;){
   bool open=digitalRead(7)||digitalRead(10);
   portENTER_CRITICAL(&mux);
   Ms t=clockMs();
   if(armed&&(open||t-beat>500||t<beat)){tripped=true;armed=false;}
   int pwm=armed&&!tripped?current.at(t):0;
   portEXIT_CRITICAL(&mux);
   if(pwm!=applied){
     ledcWrite(0,0);ledcWrite(1,0);
     if(pwm)ledcWrite(pwm>0?0:1,abs(pwm));
     applied=pwm;
   }
   if(esp_task_wdt_reset()!=ESP_OK)cut();
   vTaskDelay(1);
 }
}
static void init(){
 pinMode(7,INPUT_PULLUP);pinMode(10,INPUT_PULLUP);
 for(int i=0;i<2;i++){
   if(!ledcSetup(i,16000,8))cut();
   ledcWrite(i,0);ledcAttachPin(4+i,i);
 }
 if(esp_task_wdt_init(3,true)!=ESP_OK)cut();
 if(xTaskCreatePinnedToCore(worker,"gate",3072,nullptr,5,nullptr,0)!=pdPASS)cut();
}
static void command(char c,bool calibrated){
 Ms t=clockMs();
 bool closed=!digitalRead(7)&&!digitalRead(10);
 portENTER_CRITICAL(&mux);
 if(c=='H')beat=t;
 if(c=='F'){armed=false;current=Permit();}
 if(c=='A'&&calibrated&&closed&&!tripped&&beat>=0&&t-beat<300)armed=true;
 portEXIT_CRITICAL(&mux);
}
static Interlocks inputs(bool calibrated){
 Interlocks in;in.pose=calibrated;
 portENTER_CRITICAL(&mux);
 in.stop=tripped;in.armed=armed;
 portEXIT_CRITICAL(&mux);
 return in;
}
static void send(Permit p){
 portENTER_CRITICAL(&mux);
 current=armed&&!tripped?p:Permit();
 portEXIT_CRITICAL(&mux);
}
}

