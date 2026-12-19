#include <Arduino.h>
#include <esp_task_wdt.h>
#include <esp_timer.h>

namespace {
constexpr int testDuty = 255;
constexpr int64_t testDurationUs = 200000;
bool fired = false;
bool ready = false;
bool stopped = false;
int64_t deadline = 0;
portMUX_TYPE pulseLock = portMUX_INITIALIZER_UNLOCKED;

void pulseWorker(void*) {
  if (esp_task_wdt_add(nullptr) != ESP_OK) {
    vTaskDelete(nullptr);
    return;
  }
  portENTER_CRITICAL(&pulseLock);
  ready = true;
  portEXIT_CRITICAL(&pulseLock);
  int lastDuty = 0;
  for (;;) {
    portENTER_CRITICAL(&pulseLock);
    const int duty = !stopped && esp_timer_get_time() < deadline ? testDuty : 0;
    portEXIT_CRITICAL(&pulseLock);
    if (duty != lastDuty) {
      ledcWrite(0, duty);
      lastDuty = duty;
    }
    esp_task_wdt_reset();
    vTaskDelay(1);
  }
}

void report() {
  portENTER_CRITICAL(&pulseLock);
  const bool available = ready && !stopped;
  const bool used = fired;
  portEXIT_CRITICAL(&pulseLock);
  Serial.printf("SARATHI_PULSE_V2 ready=%d used=%d duration_ms=%d duty=%d\n",
                available, used, static_cast<int>(testDurationUs / 1000), testDuty);
}

void pulseOnce() {
  portENTER_CRITICAL(&pulseLock);
  const bool accepted = ready && !stopped && !fired;
  if (accepted) {
    fired = true;
    deadline = esp_timer_get_time() + testDurationUs;
  }
  portEXIT_CRITICAL(&pulseLock);
  Serial.println(accepted ? "PULSE_REQUESTED" : "REFUSED");
}
}

void setup() {
  pinMode(4, OUTPUT);
  pinMode(5, OUTPUT);
  digitalWrite(4, LOW);
  digitalWrite(5, LOW);
  if (ledcSetup(0, 16000, 8)) {
    ledcWrite(0, 0);
    ledcAttachPin(4, 0);
    if (esp_task_wdt_init(3, true) == ESP_OK) {
      xTaskCreatePinnedToCore(pulseWorker, "pulse", 3072, nullptr, 5, nullptr, 0);
    }
  }
  Serial.begin(115200);
}

void loop() {
  static char command[16];
  static size_t count = 0;
  static bool overflow = false;
  while (Serial.available()) {
    const int byte = Serial.read();
    if (byte == '!') {
      portENTER_CRITICAL(&pulseLock);
      stopped = true;
      portEXIT_CRITICAL(&pulseLock);
      overflow = true;
    } else if (byte == '\n') {
      command[count] = '\0';
      if (!overflow && !strcmp(command, "?")) report();
      if (!overflow && !strcmp(command, "PULSE_ONCE")) pulseOnce();
      count = 0;
      overflow = false;
    } else if (byte != '\r') {
      if (count < sizeof(command)-1) command[count++] = static_cast<char>(byte);
      else overflow = true;
    }
  }
  delay(2);
}
