# Connected Sarathi bench build

Use the directory containing voice_agent, engine, ble_comm, sensor_fusion, safety_supervisor and steering_controller. The ZIP includes the changed phone page and its test harness. Keep your existing voice backend. No cloud deployment, flash or account is required for the tests. No haptics are used.

## Repeat the tests on Windows

Open PowerShell in this directory. The scripts require standard Python 3, Node with node:test, and g++. The runner looks for the existing Webots Windows compiler and bundled Node. If Python is not on PATH, run .\test_connected.ps1 through PowerShell or use the full Python path. Source tests regenerate JSON and CSV reports. Keep the original ZIP if comparing runs.

    python ble_comm/check.py
    python ble_comm/check.py --webots
    python ble_comm/tests/play.py

The second command includes the first. Allow Webots to finish its batch. For a custom installation set WEBOTS_EXE to the complete webots.exe path first. Webots R2027a was tested. Run from a writable checkout. Only use the host fixture, never a serial motor port, for synthetic data.

In play.py type the following one line at a time. Each numerical line generates three 128 ms updates at a fixed baseline of 1106 mm. Fields are left half, right half, floor, sonar in mm. Replay starts with a simulated arm. Positive PWM points right.

    2000 2000 1106 2100
    800 2000 1106 820
    800 2000 1598 820
    reset
    2000 2000 1106 700
    800 2000 1106 2100
    800 2000 1106 820
    stop
    800 2000 1106 820
    reset
    800 2000 1106 820
    loss
    quit

Expect no drive, right drive, floor veto, reset, sonar-only veto, disagreement veto, right drive, stop and latched zero. Loss omits acknowledgements for six updates. Optional fifth field is a fault mask. Use 1 for stop, 2 stall signal, 4 disconnect, 8 stale grid, 16 partial grid, 32 processing delay, 64 stale sonar, 128 duplicate sonar, 512 stale floor or 1024 excessive sonar skew. Reset after latched faults.

## Read the evidence

* ble_comm/tests/summary.csv and frames.csv cover 19 fixed-position Webots scenarios with 22 updates each. Alert codes appear below. A low reflector provides a sonar echo for the steering cases. These tests pass on command behaviour. Inspect alert labels separately. Ground returns from an obstruction produced a possible-step label in the blocked, close and occlusion scenes. This is not a demonstrated terrain classifier or path-clearance test.
* browser_metrics.json records local Node to C++ to embedded phone code to C++ round trips using a fake GATT transport. Timing includes process pipes and JS test instrumentation. The simulated device timestamps advance independently of wall time. The first run peaked around 174 ms. Repeated measurements vary with CPU load and garbage collection. A successful virtual acknowledgement does not imply a real packet met its deadline.
* metrics.json records the Python loop and C++ evaluation time, 3780 Cartesian combinations around limits, 11 fault injections, and results for synthetic noise and loss. The finite grid checks veto invariants, not every possible input or every expected movement. Each noisy trial starts fresh. The true target is uniformly drawn between 500 and 1600 mm. Sonar and left depth sample it with independent Gaussian errors. Right depth is 2000, floor 1106. A warning means obstacle, disagreement or sonar-only. The truth threshold is 1050 mm. False negatives are missed warnings and false positives are unnecessary warnings. No measured field data, speech recognition or steering accuracy is implied.
* Loss probabilities are independent for each direction with artificial 5 to 65 ms round trips. Accepted is the complete two-way count per 1000 sends. Expired samples count overdue heartbeats, not distinct outages. The scripted loss test observes latching at the first 128 ms decision after a 500 ms timeout. The separate hardware gate polls independently. Delay tests explicitly supersede the previous challenge at 128 ms. The 180 ms limit applies only if no newer challenge exists.
* To stress the scheduler, repeat check.py under load and save each report before the next run. Compare p95, p99, maximum and error counts. Change random.Random(711) or the sigma and loss arrays in offline.py for new inputs. Verify manually labelled held-out scenes and real environmental noise before drawing accuracy conclusions.

## Voice and BLE

The browser central is embedded in voice_agent/static/index.html so the current cloud static-file allowlist needs no change. Run python ble_comm/embed.py voice_agent/static/index.html after editing phone.js. The optional desktop central voice_bridge.py uses Bleak with pairing support only for live operation. Do not connect both clients at once.

On a supported secure Web Bluetooth browser, press Connect cane and select Sarathi-S3. Use the pairing PIN from the local serial console. The app speaks changed alerts via browser speech and shows millimetres and signed duty. Zero distance means unavailable. Try 'cane status' and 'stop cane' after normal wake-word recognition. Direct phrases bypass chat once transcribed. A browser stop request is not physical confirmation. Speech capture or transcription can still require a network. Connection loss latches drive off. The page requests stop and disconnects when hidden. A mobile OS can suspend callbacks. No BLE command arms, steers or changes local thresholds. The cloud/demo state is separate. Navigation bias, camera-object messages and battery telemetry are not wired into this protocol.

UUIDs share suffix -5aaa-4911-a231-8885a4115210. Service bf081100, notifications bf081101, writes with response bf081102. All multibyte fields little endian. Notifications contain version 1 (byte), session u32, sequence u16, alert byte, four u16 ranges left/right/floor/sonar, signed PWM byte, flags byte (armed bit 0, heartbeat bit 1), CRC16 CCITT initial FFFF. Reply contains version, session, sequence, opcode 0 heartbeat or 1 latched stop and CRC. Stops are accepted even for older sequence numbers in the same session. CRC detects corruption. Pairing and encrypted permissions are configured but require hardware verification. Alert order from 0 to 9 is unknown, clear, obstacle, possible drop, possible rise or occlusion, sensor fault, sonar only, disagreement, stopped, caution.

## Firmware

In engine run pio run -e connected. The default target remains observation only. Read engine/LATERAL.md for the existing interlocks, sensor wiring and local bench calibration. The connected build replaces serial H with fresh BLE acknowledgements. Use only on a secured test stand with drive disconnected for initial checks. Keep physical power interruption and the external fault monitor. Forward L5CX uses IO8/9, floor L0X IO1/2 and sonar trigger IO12 with echo IO13 through proper 3.3 V level translation. Never connect a 5 V echo directly. Local F begins baseline calibration. Local A requires calibration, healthy interlocks and a recent linked heartbeat. Serial ! cuts drive. No remote arm or automatic restart.

Each 128 ms loop requests a sonar pulse with a 25 ms echo timeout. Range outside 20 to 4000 mm, missing, repeated, stale or skewed data inhibits drive. Sonar never picks a side. It can veto on a sonar-only obstacle, proximity below 350 mm or disagreement above 600 mm with a near reading. An unavailable echo can therefore inhibit steering in open spaces. Ground checks take priority over forward labels. A valid permit is limited to 160 ms from the oldest reading. Receipt timestamps cannot establish physical exposure age.

Further work includes physical pairing, actual GATT loss and round-trip measurements, reconnection, phone sleep, speech interruption, sensor timing, echo failures, floor occlusion, stall input, wheel direction, power faults and controlled end-to-end validation. Never use the prototype for independent walking.
Echo voltage reference [Adafruit sensor pinouts](https://learn.adafruit.com/ultrasonic-sonar-distance-sensors/pinouts).
