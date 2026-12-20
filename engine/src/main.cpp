#include <Arduino.h>
#include <Wire.h>
#include <esp_timer.h>
#include <esp_system.h>
#include <SparkFun_VL53L5CX_Library.h>
#include <VL53L0X.h>
#include "Observe.h"
#ifdef SARATHI_BLE_TELEMETRY
#include "ObserveBle.h"
#endif
using namespace observe;
VL53L0X downward;
SparkFun_VL53L5CX grid;
VL53L5CX_ResultsData results;
Engine rules;
Profile policy; // No validated mount or freshness policy supplied.
Scalar f; Grid g;
const char *device="stick01";
// Poll slightly slower than the 5 Hz front sensor to tolerate timing jitter.
constexpr Ms sensorPeriodMs=220;
char session[33],json[1536];
Ms seq=0,lastDown=-1,lastGrid=-1,healthAt=0,nextRead=0,lastLoop=0;
unsigned missedF=0,missedG=0,timeouts=0,errors=0,loopMs=0;
bool downFailed=false,gridFailed=false;
bool readyF=false,readyG=false,wasBad=false,manual=false;
Ms nowMs(){return esp_timer_get_time()/1000;}
void stopPins(){digitalWrite(4,LOW);digitalWrite(5,LOW);}
Ms beginRecord(const char* kind,Ms t){
 Ms id=seq++;
 Serial.printf("{\"schema\":2,\"device\":\"%s\",\"session\":\"%s\",\"boot_id\":\"%s\",\"seq\":%lld,\"tick_ms\":%lld,\"utc\":null,\"kind\":\"%s\"",device,session,session,id,t,kind);
 return id;
}
void health(){
 Ms t=nowMs();healthAt=t+15000;
 char a[24],b[24];
 beginRecord("health",t);
 Serial.printf(",\"firmware\":\"observe-front-2\",\"reset_reason\":%d,\"uptime_ms\":%lld,\"free_heap_bytes\":%u,\"loop_ms\":%u,\"i2c_errors\":%u,\"missed_floor\":%u,\"missed_front\":%u,\"floor_init\":%s,\"front_init\":%s,\"last_good_ms\":{\"floor\":%s,\"front\":%s},\"queue_depth\":null,\"reconnect_count\":null}\n",
 int(esp_reset_reason()),t,ESP.getFreeHeap(),loopMs,errors,missedF,missedG,readyF?"true":"false",readyG?"true":"false",num(lastDown,a),num(lastGrid,b));
}
template<typename T>void arrayField(const char *key,const T* a){
 Serial.printf(",\"%s\":[",key);for(int i=0;i<16;i++)Serial.printf("%s%lu",i?",":"",(unsigned long)a[i]);Serial.print("]");
}
void readDown(){
 f.seq=-1;downFailed=true; if(!readyF){missedF++;return;}
 downFailed=true;Ms start=nowMs();
 if(!(downward.readReg(0x13)&7)||downward.last_status!=0){missedF++;if(downward.last_status)errors++;return;}
 int mm=downward.readRangeContinuousMillimeters();if(downward.last_status){errors++;missedF++;return;}
 bool timed=downward.timeoutOccurred();Ms tick=nowMs();
 downFailed=timed||!mm;timeouts=timed?timeouts+1:0;
 f.tick=tick;f.mm=mm;f.timeout=timed;f.seq=beginRecord("vl53l0x",tick);
 if(timed||!mm||mm>4000)missedF++;else lastDown=tick;
 Serial.printf(",\"bus\":0,\"address\":41,\"raw_mm\":%d,\"timeout\":%s,\"measurement_status\":null,\"duration_ms\":%lld,\"budget_us\":%u,\"consecutive_timeouts\":%u}\n",mm,timed?"true":"false",tick-start,downward.getMeasurementTimingBudget(),timeouts);
}
void readGrid(){
 g.seq=-1;gridFailed=true;
 if(!readyG || !grid.isDataReady()){missedG++;return;}
 if(!grid.getRangingData(&results)){missedG++;errors++;return;}
 g.tick=nowMs();g.seq=beginRecord("vl53l5cx",g.tick);
 Serial.print(",\"bus\":1,\"address\":41,\"shape\":[4,4],\"order\":\"serial_row_major\",\"raw_mm\":[");
 int miss=0,zero=0;
 for(int i=0;i<16;i++){
    if(i)Serial.print(",");
    int st=results.target_status[i];
    if(results.nb_target_detected[i]&&(st==5||st==9)&&results.distance_mm[i]>=0){
      g.mm[i]=results.distance_mm[i];if(!g.mm[i])zero++;Serial.print(g.mm[i]);
    }else{g.mm[i]=-1;miss++;Serial.print("null");}
 }
 gridFailed=miss||zero;
 if(!miss&&!zero)lastGrid=g.tick;
 Serial.printf("],\"positive_count\":%d,\"missing\":%d,\"zeros\":%d,\"driver\":\"SparkFun-1.0.3\",\"target_selection\":\"strongest\",\"targets_per_zone\":1,\"signal_unit\":\"kcps/SPAD\",\"ambient_unit\":\"kcps/SPAD\"",16-miss-zero,miss,zero);
 arrayField("target_status",results.target_status);arrayField("nb_target_detected",results.nb_target_detected);
 arrayField("signal_per_spad",results.signal_per_spad);arrayField("ambient_per_spad",results.ambient_per_spad);
 arrayField("range_sigma_mm",results.range_sigma_mm);arrayField("reflectance_pct",results.reflectance);arrayField("nb_spads_enabled",results.nb_spads_enabled);
 Serial.println("}");
}
int samples[15],nCal=-1;
void calibrate(){
 if(nCal<0||manual)return;
 if(downFailed||f.mm<100||f.mm>2000){nCal=0;return;}
 samples[nCal++]=f.mm;
 if(nCal<15)return;
 std::sort(samples,samples+15);
 bool stable=samples[14]-samples[0]<=60;
 if(stable){
   policy.id="bench-only";policy.age=550;policy.skew=150;
   policy.lo=1;policy.hi=4000;policy.nearMM=900;policy.release=1100;
   policy.change=150;policy.confirm=2;policy.recover=3;policy.baseline=samples[7];
 }
 nCal=-1;
 beginRecord("calibration",nowMs());
 Serial.printf(",\"accepted\":%s,\"baseline_mm\":%d}\n",stable?"true":"false",policy.baseline);
}
void decide(){
 Ms t=nowMs(),id=seq++;auto d=rules.assess(f,g,t,policy,policy.valid(),manual);
 int n=encode(json,sizeof json,d,f,g,device,session,id,t,"bench",policy);
 if(n>0 && n<(int)sizeof json)Serial.println(json);
 beginRecord("motor_gpio",nowMs());
 Serial.printf(",\"action_id\":\"stop-%lld\",\"decision_seq\":%lld,\"io4\":%d,\"io5\":%d,\"running_flag\":false,\"physical_motion\":null}\n",id,id,digitalRead(4),digitalRead(5));
 bool bad=!strcmp(d.state,"degraded")||downFailed||gridFailed||manual||!readyF||!readyG;
 if(bad!=wasBad||t>=healthAt){health();wasBad=bad;}
}
void setup(){
 pinMode(4,OUTPUT);pinMode(5,OUTPUT);stopPins();
 Serial.begin(115200);delay(700);
 snprintf(session,sizeof session,"%08x%08x%08x%08x",esp_random(),esp_random(),esp_random(),esp_random());
 bool a=Wire.begin(1,2,400000),b=Wire1.begin(8,9,400000);
 downward.setBus(&Wire);downward.setTimeout(50);
 readyF=a&&downward.init();if(readyF)downward.startContinuous(100);
 readyG=b&&grid.begin(0x29,Wire1)&&grid.setResolution(16)&&grid.setRangingFrequency(5)&&grid.setTargetOrder(SF_VL53L5CX_TARGET_ORDER::STRONGEST)&&grid.startRanging();
 errors=(!readyF)+(!readyG);
#ifdef SARATHI_BLE_TELEMETRY
 observation_ble::init();
#endif
 health();nextRead=nowMs()+sensorPeriodMs;
}
void loop(){
 stopPins();
 Ms t=nowMs();loopMs=lastLoop?unsigned(t-lastLoop):0;lastLoop=t;
 while(Serial.available()){int c=Serial.read();if(c=='F'&&!manual){policy=Profile();rules=Engine();nCal=0;beginRecord("calibrating",nowMs());Serial.println("}");}
 if(c=='!'){manual=true;stopPins();beginRecord("manual_stop",nowMs());Serial.println("}");decide();}}
 if(t>=nextRead){nextRead=t+sensorPeriodMs;readDown();readGrid();
#ifdef SARATHI_BLE_TELEMETRY
 observation_ble::publish(f,g);
#endif
 calibrate();decide();}
 delay(2);
}



