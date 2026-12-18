# AEGIS Observe Front 2 • ESP32-S3 N16R8

Open this directory in VS Code with PlatformIO. The PDF observation policy is retained with changed sensor roles. Schema 2 is incompatible with the old schema 1 collector. No AWS, phone, sonar or motor supply required.

## Connect with USB unplugged

| Module | SDA | SCL | Bus | Initial mount measured from floor |
|---|---|---|---|---|
| VL53L5CX front | IO8 | IO9 | Wire1 | 640 mm, 5 degrees above horizontal |
| VL53L0X floor | IO1 | IO2 | Wire | 450 mm, 24 degrees below horizontal |

Use a common GND. Use 3V3 only for breakouts rated for 3.3 V supply and 3.3 V logic. Check the breakout documentation and pull-ups before applying power. Keep both at address 0x29 on separate buses. Keep GPIO4/5, the DRV8833, batteries, buzzer and HC-SR04 disconnected. The previous drawings have different assignments.

## Run

Plug a data cable into USB-UART. Open the PlatformIO terminal. Substitute your port.

    pio device list
    pio run -e uart -t upload --upload-port COM7
    pio device monitor -p COM7 -b 115200

If connecting stalls, hold BOOT, tap EN and release BOOT once connecting. Close the monitor before uploading again. Reset after opening the monitor to see startup health. If either front_init or floor_init is false, disconnect USB and check the corresponding bus and supply before retrying.

## Stationary fixture only

1. Secure the mount over a flat floor. Point the grid at a broad, diffuse surface around 1.5 m away filling all zones. Inspect vl53l0x.raw_mm and vl53l5cx.raw_mm. Decision state starts unknown or degraded.
2. Send uppercase F. Keep still for 15 consecutive downward samples (about six seconds). A missing, timed-out or out-of-range sample restarts the count. The median becomes baseline_mm if readings are 100–2000 mm with spread at most 60 mm. Look for accepted true. Retry F if rejected. Recalibrate after reset or any pose change. There is no tilt compensation.
3. Three complete clear pairs should produce nominal. Move a card to 600 mm in front for two readings. Expect forward_obstacle. Sweep across the view to identify sector_min_mm order. Entries are first column, middle two, last column in driver order. Verify orientation physically before assigning left/right.
4. Return to clear. Move a test panel in the floor beam farther away by at least 150 mm of slant range for two samples for possible_drop, closer for possible_step. A missing return means degraded. Never approach a real edge for this test.
5. Send ! to latch manual_stop until reset. Every decision always gives STOP and pulse_ms 0. GPIO logs do not establish physical motion.

## Data path

src/main.cpp samples every 400 ms and calls Engine::assess in src/Observe.h locally. JSON lines link decisions to raw records by session and sequence. The 4 by 4 grid uses target status 5 or 9 with a detected target. Missing or zero zones inhibit nominal and trigger degraded. Bench cutoffs are 550 ms age, 150 ms pair skew and 1–4000 mm numeric range. Ages measure host read time on the MCU, not physical exposure. Any zone at or below 900 mm for two samples confirms an obstacle. Three samples at or above 1100 mm release it. Ground hazards take priority when both are confirmed. Feedback is descriptive only. No validated walking, steering or stopping capability. Earlier simulation used 8 by 8 plus sonar and different timing.

Host regression from this folder with g++ available

    g++ -std=c++17 test.cpp -o test.exe
    .\test.exe

Expected output is 16 decision records and exit code 0. See example.jsonl for captured test records.
