# Sarathi lateral bench build

Keep engine, safety_supervisor, steering_controller and steering_tests side by side. The default uart build remains observation only. The lateral build uses the existing Observe.h classifier with fixture thresholds and separate lateral_decision records. Voice, sonar and cloud services are outside this build.

## Signal path

engine/src/lateral.cpp reads VL53L5CX on IO8/9 (forward 4x4) and VL53L0X on IO1/2 (floor). Pipeline::run calls Engine::assess, Steering::plan and Supervisor::check. Drive.h owns PWM outputs. Negative duty means left, positive right and zero coast. Removing drive cannot halt a person or guarantee that a wheel has stopped.

The fixture polls every 128 ms. Two near readings at or below 1050 mm latch a forward hazard. Three at or above 1250 mm release it. The planner compares minimum clearance across each half of the grid. It needs 1500 mm on the preferred side and 300 mm advantage. It ramps by at most 12 counts per update toward a 64/255 cap. Ambiguity or veto cuts output immediately. Opposite commands need 256 ms between nonzero permits. Two columns cannot establish body-width clearance.

The supervisor checks raw streams, sequence, age, timestamp skew, calibration, the chosen half, distances under 350 mm and floor deviations of at least 150 mm before waiting for terrain confirmation. A permit ends 160 ms after the older read. Timestamps reflect MCU reads. Exposure latency is unknown. An armed processing gap above 240 ms latches a lock. A separate FreeRTOS task polls expiry and interlocks with a 3 s task watchdog configured for panic. No software watchdog guarantees a cut during total chip failure. Use independent motor power interruption.

## Secured bench only

1. Keep motor power disconnected. Open engine in PlatformIO. Build with pio run -e lateral. For USB UART use pio run -e lateral -t upload --upload-port COM7 with the actual port. Monitor at 460800 baud. Upload replaces firmware.
2. Use the existing I2C wiring and shared ground. GPIO4/5 drive the DRV8833 inputs. GPIO7 expects a normally closed stop contact to ground. GPIO10 expects an external fault monitor that holds low only while healthy and opens on stall or fault. Both use internal pull-ups. Open wiring prevents arming. Actual stall detection requires separate hardware. Do not bypass interlocks.
3. Secure the assembly with the wheel raised and drive supply off. Send F on clear stationary ground. Fifteen stable floor readings set the median. Check accepted, baseline_mm and the raw grid. Move a card across the view to verify the user's left maps to left_mm. If reversed define MIRROR_COLUMNS for the lateral build and rebuild. Check wheel polarity independently on a restrained fixture before any loaded trial.
4. Inspect requested while disarmed. A left obstruction with a clear right half should produce a positive request. permit_pwm stays zero until armed. On an instrumented fixture the serial host must send uppercase H every 100 ms and a single A after calibration with both inputs healthy. H alone cannot arm. Losing heartbeat for over 500 ms while armed, opening an interlock while armed or sending ! latches shutdown until reset. F disarms and recalibrates. Never arm on a person.
5. Log lateral_decision fields requested, permit_pwm, reason and until_ms. Permits are not measured movement. The original README describes the observation target only.

## Reproduce

From steering_tests on Windows with Webots R2027a, Python and g++ run python run.py. Set WEBOTS_EXE if needed. Run g++ -std=c++17 check.cpp -o check.exe and then .\check.exe for direct supervisor assertions. Webots loads worlds/Drive.wbt, sends observations through the C++ host and applies the approved duty to the wheel velocity target. See frames.csv and summary.csv. Each of 17 scenarios has 22 updates. Inputs use nearest of each 2 by 2 group from 64 forward rays and one downward ray. A known flat reference is taken at the start of each scenario.

The cane stays fixed. These tests verify commands and wheel rotation direction. They do not measure path clearance, steering force, user response or stopping distance. Freeze injects a time jump, not an MCU crash. Occlusion intercepts the floor beam after calibration. Calibration with a blocked beam, tilt, smaller floor changes, poor returns and walking require further validation. The simulation omits physical noise, real sensor latency and PWM electronics. Thresholds are provisional.

## Angle control on a simulated fixture

`steering_controller/AngleSteering.h` accepts a relative wheel turn of up to 30° within a ±40° test envelope around a homed encoder. Each request must have a new ID. The gate requires speech completion for its Stop announcement, a separate stopped confirmation, closed stand interlocks and a fresh local obstacle permit in the same direction. Stale wheel feedback and an opened interlock cancel the turn. Output tapers toward the target and goes to zero within the simulated 2° stopping tolerance.

The new angle gate is exercised in `steering_tests/check.cpp`. It has no wiring adapter to the board. The N20 speed rating is insufficient to measure steering angle. A powered angle test needs actual feedback on the steering output, a measured home position, a physical stop circuit and a verified fault input. Use a guarded stand and an independent motor cutoff before arming.

On 2026-12-19, the raised-wheel test showed `FWD` spinning counterclockwise and `REV` spinning clockwise from the operator's viewing side. The operator reported that clockwise pushes the cane tip right and counterclockwise pushes it left. For this measured orientation, the reported map is `FWD` left and `REV` right. Recheck after rewiring or reversing the wheel mount. The phone measures the rotation of the cane itself.

## One-shot motor check

The separate PlatformIO target `motor_pulse` is for a guarded stand only. It uses GPIO4 and GPIO5 for the driver and leaves GPIO7 and GPIO10 untouched. The current startup test requests one 200 ms pulse at full duty per boot. The AA pack switch is the independent physical cutoff and must be within reach. A supervised worker clears PWM at expiry. The test can show whether the wheel moves under this command. It has no rotation counter.

With the fixture firmware installed and the native USB connected to a Windows laptop, run `tools/motor_pulse.py` with the verified ESP32 COM port. The launcher checks the firmware, requires an attended fixture confirmation, speaks **Stop**, and rechecks one-shot readiness before requesting the pulse. Installing the fixture firmware replaces the current board program. Keep motor power disconnected during firmware changes.
