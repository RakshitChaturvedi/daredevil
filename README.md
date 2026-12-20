# Daredevil

Daredevil is an assistive cane prototype for people who are blind or have low vision. It explores a practical question: when a chair blocks the intended path, can a cane tell its user which side looks open, and when there is too little evidence to suggest a turn?

A forward sensor measures distance in 16 zones. A second sensor watches the ground. The phone-guidance software combines those readings with camera regions and heading to give spoken cues. Motor experiments run separately on a supervised stand. Physical chair avoidance, powered turns and a campus walk remain open validation tasks.

![Four team members assembling the sensors and wiring on the cane shaft](documents/images/team-assembly.jpeg)

## How a chair becomes a navigation cue

1. **Measure the scene.** The ESP32-S3 reads a VL53L5CX facing ahead and a VL53L0X aimed at the floor. The first supplies a 4 × 4 grid of distances. The second supplies one distance along its beam, which the software compares with a clear-floor baseline.
2. **Match the camera to the ranges.** The corridor engine checks whether a camera region overlaps nearby returns in the same columns. A chair visible at the far end of a hallway is different from one blocking the next few steps.
3. **Check the intended direction.** The mounted phone supplies heading. If the intended corridor is blocked, the engine evaluates the sides. Two agreeing camera frames and a fresh range check are required to confirm an opening. Uncertain evidence can prompt a stationary rescan. A floor hazard interrupts the cue.
4. **Tell the user what changed.** The phone presents the cue in speech and on screen. The user supplies forward motion. The corridor bench can record the inputs, heading and decision together so a developer can replay an unexpected suggestion.

## Hardware and control paths

| Setup | Connection and purpose |
| --- | --- |
| Phone guidance bench | Android Chrome reads the two optical sensors from the ESP32 over USB. A local laptop server or hosted HTTPS endpoint processes the guidance request. |
| Connected steering bench | A separate firmware target adds ultrasonic range as a cross-check. The ESP32 evaluates the ranges locally and gates lateral motor output. BLE carries status, heartbeat acknowledgements and stop requests. Arming is local. |
| Supervised wheel fixture | A DRV8833 drives the N20 gearmotor. The operator checks polarity and stop behavior on a stand before attempting a measured turn. |

![Cane shaft on a workbench with mounted boards, jumper wires and the detached omni wheel](documents/images/prototype-bench.jpeg)

<details>
<summary>View the original two-sensor circuit drawing</summary>

![Original Sarathi circuit showing the two range sensors, ESP32-S3, motor driver, battery pack and N20 motor](documents/images/two-sensor-circuit.jpeg)

The drawing covers the two optical sensors and motor circuit. For the connected firmware's additional ultrasonic input and interlocks, use the [hardware guide](documents/hardware.md).

</details>

## Voice, maps and AWS

The voice agent uses **Amazon Transcribe** for speech input and **Amazon Polly** for spoken responses. **Amazon Location Service** supports place lookup and pedestrian route requests. This gives a destination such as a campus building a route direction, while the cane checks the space immediately ahead. **Amazon Bedrock** supports the voice and vision agent. In the optional model-review workflow it can review a sensor-verified opening or abstain. Motor permission stays on the bench controller.

## Try the campus rehearsal

With Python 3.11 or newer, open Windows PowerShell at the repository root and run the following commands.

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r guidance/requirements-dev.txt
.\.venv\Scripts\python.exe guidance/phone_server.py --port 18791
```

Open [the rehearsal](http://127.0.0.1:18791/rehearsal), select **Run route**, then **Simulate next heading reading** when prompted. The laptop supplies a synthetic route, sensor readings and headings. You can follow a chair detour, a floor warning and recovery without a cane or AWS account.

## Explore the project

| Goal | Where to start |
| --- | --- |
| Understand how a range reading becomes a cue, and where AWS fits | [System architecture](documents/architecture.md) |
| Identify the electronics and choose firmware for a bench task | [Hardware and firmware](documents/hardware.md) |
| Reproduce the rehearsal, inspect test results or replay a decision | [Testing and evidence](documents/testing.md) |
| Connect an Android phone over USB or operate a stand fixture | [Phone and fixture runbook](guidance/PHONE.md) |
| Capture real ranges from a board on a laptop | [Sensor capture tools](tools/README.md) |

## Repository map

| Directory | Contents |
| --- | --- |
| [guidance/](guidance/) | Corridor decisions, phone bench, synthetic rehearsal and decision replay |
| [engine/](engine/) | PlatformIO environments and ESP32 firmware entry points |
| [sensor_fusion/](sensor_fusion/) and [steering_controller/](steering_controller/) | Range cross-checks and lateral steering requests |
| [safety_supervisor/](safety_supervisor/) | Conditions for granting, withholding or expiring a motor permit |
| [ble_comm/](ble_comm/) | Connected protocol, host fixtures and Webots regression artifacts |
| [voice_agent/](voice_agent/) | Speech, destination lookup, navigation and phone interface |
| [tools/](tools/) | USB sensor capture and visualization |

## Test and inspect a result

On Windows, the connected suite uses Python, Node.js and a C++ compiler. For the simulator batch, the project documents Webots R2027a and its bundled compiler. Run one of these from PowerShell at the repository root:

```powershell
.\test_connected.ps1           # Offline protocol, fusion and phone-handler checks
.\test_connected.ps1 -Webots   # Repeat those checks and run the Webots scenarios
```

After a completed batch, open `ble_comm/tests/report.html` for scene-level results. In an approach scenario, **first warning distance** measures where the first alert occurred. The suite checks the hazard label separately. To investigate a particular warning, compare its sensor readings, alert and permitted motor output in the frame trace. [Webots methodology](WEBOTS_TESTING.md)

## What has been demonstrated?

The [committed Webots results](ble_comm/tests/summary.csv) contain 56 scenarios that passed their required assertions. The [project handoff](SARATHI-HANDOFF.md) separately records simulated left and right detours and tests of phone guidance, USB, voice and navigation. Those results describe software behavior under the recorded conditions. Real-world mobility performance still needs evaluation.

The handoff reports **36 guidance and mocked AWS tests, 10 USB tests, 6 navigation tests and 9 hands-free voice tests**. In the campus rehearsal, both detour directions completed a simulated scan, turn, floor stop, recheck and route turn. Physical chair trials, powered turns under load and live route lookup on the target campus remain pending.

![Team examining the prototype electronics together at a workbench](documents/images/team-bench.jpeg)

Daredevil was previously called **Sarathi**. Older diagrams, firmware identifiers and deployment resources retain that name. Use their recorded identifiers when connecting to an existing device or stack.

