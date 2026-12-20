# AEGIS assistive stick build log

**Snapshot through 18 December 2026.** This is the consolidated build reference for the four-foot CPVC prototype. The latest assignment is **VL53L5CX forward**, **VL53L0X downward**, and **SmartElex active buzzer on IO6**. Older drawings and the AWS decision specification describe earlier sensor roles. Use the wiring and assignments in this log for the present build.

## 1. What works and what is still open

| Subsystem | Latest evidence |
|---|---|
| ESP32-S3 | Connected over USB Serial/JTAG and responds at 115200 baud. |
| Motor drive | User observed wheel rotation through the DRV8833. Later tests confirmed both direction signals and automatic return to idle. Physical direction, exact turn count and loaded steering have not been logged. |
| AA supply | User measured **+4.4–4.5 V** across driver VCC and GND before the successful test. Four alkaline AAs are nominally 6 V. The reason for the lower reading and the voltage during rotation remain unknown. |
| EEP and fuse | One **47 kΩ** resistor and the **2 A** blade fuse are installed per user report. The driver ran with these connections. |
| Capacitors | Both are shown as provisions in the circuit. Neither was installed for the reported motor test. The blue 100 µF, 63 V part was identified. The small ceramic marking still needs confirmation. |
| Forward VL53L5CX | Initializes at 0x29 on IO8/IO9. In the latest capture, all six frames had no valid distance in any of the 16 zones. Earlier captures had positive readings, missing zones and one session with repeated zeros. |
| Downward VL53L0X | Initializes at 0x29 on IO1/IO2. Latest capture showed **118–127 mm** over 16 reads with zero timeouts. Its flat-floor baseline at the final mount is still unverified. |
| Buzzer | SmartElex active module, SIG on IO6. ESP32 acknowledged three short pulses and later three longer pulses. Supply voltage and sound level were not measured. |
| Cloud | Local conversion of a real sensor log succeeded. AWS ingestion and storage have not been verified. |

## 2. Full circuit and connections

![AEGIS full circuit with switched battery supply, DRV8833, ESP32-S3, both sensors and the active buzzer](AEGIS-Full-Circuit-Current.png)

[Scalable circuit diagram](AEGIS-Full-Circuit-Current.svg) · [Physical DRV pin order and motor-only diagram](AEGIS-Motor.png) · [Four-pin fuse holder detail](AEGIS-Fuse.png)

### Motor power, control and outputs

| From | To | Detail |
|---|---|---|
| Switched AA pack red (+) | Verified F1 holder terminal A | 2 A MINI/ATM blade fuse in the positive lead. |
| Verified F1 holder terminal B | DRV8833 VCC | Fused motor rail, called VM on the IC datasheet. This rail does not connect to ESP32 5V or 3V3. |
| AA pack black (−) | DRV8833 GND | Short return lead. |
| ESP32 GND | Same DRV8833 GND junction | Shared reference for the control signals. USB supplies the ESP32. |
| ESP32 IO4 | DRV8833 IN1 | Channel A direction input. |
| ESP32 IO5 | DRV8833 IN2 | Channel A direction input. |
| Fused DRV8833 VCC | One leg of R1, 47 kΩ | Resistor is nonpolar. |
| Other R1 leg | DRV8833 EEP | Sleep pull-up used with J2 left alone. No direct short from EEP to VCC. |
| DRV8833 OUT1 | N20 white lead | H-bridge motor terminal A. |
| DRV8833 OUT2 | N20 orange lead | H-bridge motor terminal B. Neither motor lead connects directly to GND. |
| C1 positive, if fitted | DRV8833 VCC | Place the 100 µF, 63 V electrolytic close to the driver. |
| C1 stripe-marked negative | DRV8833 GND | Observe capacitor polarity. |
| C2, if confirmed as 104 | One leg per motor tab | 100 nF ceramic across both motor terminals. Either orientation. |

Driver as viewed from the label side, with J2 at the top. The rows below show physical positions only.

```text
             DRV8833
         ┌─────────────┐
     IN4 ●      J2     ● EEP
     IN3 ●             ● OUT1
     GND ●             ● OUT2
     VCC ●             ● OUT3
     IN2 ●             ● OUT4
     IN1 ●             ● ULT
         └─────────────┘
```

IN3, IN4, OUT3, OUT4 and ULT are unused in this build. Use the labels on the actual module before plugging in. Avoid placing leads from two different electrical nodes in the same breadboard row. On a conventional breadboard, the A–E group and F–J group in each numbered row are separate across the center slot. Check any split supply rail. The breadboard and jumpers were used for bench work. For an assembled moving stick, secure the connections and use suitably rated wiring and joints on the battery, fuse and motor paths.

### Sensor and buzzer wiring

| Device | Power | Ground | Signal wires | Other pins |
|---|---|---|---|---|
| SmartElex VL53L5CX, forward 4 × 4 | Module **3V3** → ESP32 **3V3** | GND → ESP32 GND | **SDA → IO8**, **SCL → IO9** | INT, RST and auxiliary pins left open. |
| VL53L0X breakout, downward distance | Breakout **VIN** → ESP32 **3V3** on the tested 3.3 V-compatible board | GND → ESP32 GND | **SDA → IO1**, **SCL → IO2** | XSHUT and any sensor interrupt pin left open. |
| SmartElex active buzzer | VCC → existing module-rated supply. Actual rail was not recorded. | GND → ESP32 GND | **SIG → IO6** | NC left open. Read the module labels before using cable colours. |

Both ToF devices use Arduino's 7-bit I²C address **0x29**, so they each have their own SDA/SCL pair. They share 3.3 V and GND. The SmartElex board's `0x52` marking is the 8-bit write-address form of `0x29`. ESP32 IO6 is assigned to the active buzzer and is unavailable for a future haptic driver unless the allocation changes. Keep the AA rail separate from the USB-powered electronics.

### Fuse and meter procedure that resolved the motor test

1. With the holder isolated and unpowered, choose a pin from each clip. Test the two outer pins first. With the fuse out, resistance should show open. With the fuse installed, it should be close to the probe-to-probe reading. Removing it should restore open. If this sequence fails, find the correct pair before wiring. Leave the spare pins isolated.
2. Before rewiring, switch the pack off, unplug USB and remove the cells. Keep the fused positive route insulated and check polarity after reconnecting. Attach each meter lead to a separate known electrical node. In a breadboard use a male jumper in the corresponding connected row and probe the exposed end. Keep the metal ends apart.
3. The yellow DT830D setting is **20 V DC**, black lead in **COM**, red lead in **VΩmA**. Measure red on DRV VCC and black on DRV GND. The earlier `−5.8 V` was ambiguous. The subsequent **+4.4–4.5 V** confirmed the intended polarity during the reported check.
4. If troubleshooting an idle driver, measure EEP relative to GND and check it reaches the high threshold. Check motor outputs across OUT1 and OUT2 with the motor unplugged. The sign at those two outputs should reverse with the command. Keep the wheel clear for powered tests and switch the pack off afterward.

References from the hardware bring-up include the [TI DRV8833 datasheet](https://www.ti.com/lit/ds/symlink/drv8833.pdf), [Robu PCB fuse holder](https://robu.in/product/small-pcb-car-automotive-blade-fuse-holder/) and [ST ToF field-of-view guide](https://www.st.com/resource/en/application_note/an5894-description-of-the-fields-of-view-of-stmicroelectronics-timeofflight-sensors-stmicroelectronics.pdf).

## 3. Mechanical build and sensor placement

- The user reported a **4-foot CPVC pipe**, tee and bottom **120° bend**. The N20 is fitted in the lower bend with double-sided tape. The printed adapter joins the motor shaft to the **58 mm omni wheel**, also secured with tape in the reported assembly. A separate printed motor cradle was superseded by the fitting-based mount.
- The photos gave approximately **10 mm exposed shaft length**, **27–28 mm wheel bore depth**, and roughly **25 mm insert length**. Existing hub files include fit gauges and several trials. The exact printed revision and the final retention hardware were not confirmed, so use the physical part when measuring fit. Check that the hub clears the gearbox and rollers and inspect tape for slip after reversals.
- The intended wheel axle runs front-to-back so the driven wheel can move the cane tip sideways while the rollers allow fore-aft travel. Bench rotation and movement under load are separate tests. Secure the assembly before evaluating repeated lateral motion and manual override.
- The proposed **100 × 68 × 50 mm** clear-lid enclosure holds the ESP32 and driver below the grip, with USB access and strain relief. The AA pack straps below it, with the fuse near battery positive. Check actual internal clearance with the lid shut. A full-size breadboard will not fit this enclosure. An insulating tray and small perfboard are practical for the moving prototype.

### Final sensor placement plan

Hold the stick normally with the wheel on a flat floor. Measure **vertically from the floor to the optical center**, rather than along the pipe. Both sensors face the walking direction with clear optical windows.

| Sensor | Lens height | Aim and mount |
|---|---|---|
| Forward VL53L5CX | **50 cm**, or **45 cm** if the boards and mounts clear each other | Tape behind the board on the forward side of the pipe. Aim near level, within roughly 10° as a starting point. Test a target in the center, then left and right. Lower zones may see the floor. |
| Downward VL53L0X | **43 cm** | Aim **35° below horizontal**. Strap a flat plastic carrier to the pipe with two zip ties. Use a rigid wedge behind the board, thick end up. Leave slack near the cable connector. |

To aim the L0X without a protractor, mark the point directly below its lens and a second point **61 cm forward**. Aim at the second mark. The center beam length at this geometry is about **75 cm**. Record the actual flat-floor value and test how it changes as the cane tilts. The most recent **12 cm** measurement is much shorter than that geometric reference. Check for an obstruction or aim error before treating it as a ground measurement.

[Sensor aim diagram](AEGIS-Sensor-Aim.png) · [Close-up of the L0X carrier and wedge](AEGIS-L0X-Mount.png) · [Single hub assembly and trial dimensions](Single-hub/Assembly.md)

## 4. Firmware and tests in order

1. **Sensor bring-up.** The SmartElex header was loose during the first failed test. The user soldered the header and later observed 4 × 4 readings. The screens and logs used `--` for an invalid or unavailable zone. Values are in mm. Earlier sensor roles were later swapped by the user.
2. **Motor bring-up.** The N20 turned directly on the AA pack but initially stayed silent through the driver. EEP was left empty, J2 appeared open in the isolated continuity check, and polarity readings were uncertain. After wiring a single 47 kΩ pull-up, adding the fuse and confirming a positive supply measurement, the user observed rotation through the driver.
3. **Combined diagnostics.** The ESP32 was identified over USB. Both ToF sensors initialized on separate buses. The buzzer was driven from IO6 with 180 ms and 650 ms beep patterns. Serial acknowledgements confirmed that the pins were driven.
4. **Direction tests.** A forward 0.8 s pulse produced IO4=1 and IO5=0. Reverse produced IO4=0 and IO5=1. The firmware returned both to LOW. Later repetitions used short pulses totaling about 3 s per direction, then about 5 s per direction. ESP32 acknowledgements confirm the output state and final stop. There is no encoder, and FWD/REV do not identify viewing-side clockwise without a visual check.
5. **Latest sensor capture.** All six forward grids had `--` in every zone. The downward sensor returned 118–127 mm with no timeouts. Test the forward sensor with a matte box 30–50 cm ahead and repeat the downward baseline measurement with the wheel on a flat floor.

### Current serial commands

The [combined sketch](AEGIS_Bench/AEGIS_Bench.ino) uses **115200 baud** and newline-terminated commands. The older motor-only sketch uses different commands. Use the combined sketch for the table below.

| Command | Behaviour |
|---|---|
| `?` | Reports IO4, IO5 and running state. |
| `i` | Initializes the two I²C buses after boot and begins sensor output. It only attempts initialization when neither sensor has initialized. Reset first if you need to retry after a partial initialization. |
| `FWD` | IO4 HIGH, IO5 LOW for up to 800 ms. |
| `REV` | IO4 LOW, IO5 HIGH for up to 800 ms. |
| `STOP` or `s` | Returns both motor pins to LOW. Incoming serial data during a pulse also interrupts that pulse. |
| `b` | Three 180 ms buzzer pulses with 220 ms gaps. |
| `B` | Three 650 ms buzzer pulses with 220 ms gaps. |

Close Arduino Serial Monitor if a separate USB script needs the port. Locate it with `python3 -m serial.tools.list_ports -v`. The port seen during bench testing was `/dev/cu.usbmodem1101`. This bench firmware pauses sensor reads during motor pulses and buzzer patterns. It is used for manual testing. Continuous sensing and local fault handling need verification before automatic steering.

## 5. Data, AWS and decision layer

- The local telemetry converter preserves **20 forward-point readings and eight 4 × 4 frames from an earlier bench log**. Those are sensor data captured before the latest role swap, so retain device model, physical orientation and mounting configuration per session. The archived samples lack original timestamps.
- Store the raw 16 distances, grid order, missing and zero counts, L0X distance and timeout, device/session/sequence, acquisition timestamps when available, firmware and calibration version. Add sensor quality diagnostics, power/reset records and motor/buzzer events as instrumentation is added. Motor pin state and observed wheel motion are separate fields. Future phone location, motion and vision features should be optional and consented.
- The agreed prototype data path is **ESP32 USB → laptop gateway → AWS IoT Core → private S3 archive**, with the phone gateway proposed for portability. The sample uploader publishes to `aegis/v1/stick01/archive`. No AWS data upload or deployment was verified here.
- The decision schema uses evidence references, input age and quality, derived features, assessment, reason codes and intended feedback. The supplied v1 contract is **observation-only** and keeps motor intent at STOP. Rework its feature mapping before using the new placement. Forward becomes the VL53L5CX grid and floor becomes the single VL53L0X reading. Preserve older replay data under its original orientation. Missing or zero ranges cannot be taken as clear ground.
- Keep time-sensitive alert and motor logic local. Use historical replay and accessibility observations as the first cloud use cases. IRIS is a head-mounted camera guidance project. Shepherd and Stanford's Augmented Cane are closer precedents for powered-wheel assistance. AEGIS's candidate contribution is low-cost ground ranging and a useful directional cue, which still require measurement under load.

[Decision and AWS specification](AEGIS-Decision-and-AWS.pdf) · [Editable specification](AEGIS-Decision-and-AWS.docx) · [Telemetry starter instructions](AEGIS-AWS/README.md) · [Implementation package](AEGIS-Implementation.zip)

## 6. Parts and next verification

| Item | Reference or status |
|---|---|
| DRV8833, SmartElex VL53L5CX, 58 mm omni wheel | Robu 699498, R101042 and 22610 in the original order. |
| Switched four-AA holder, PCB fuse holder and blade fuse | Robu 44304, R260426 and R182136. Fuse is Littelfuse 0297002.H, with a spare ordered. |
| Clear-lid box, zip ties and pack strap | Robu R260517, 18287 and 45918. Final enclosure fit unverified. |
| N20 geared motor | The selected model was a nominal 6 V, 60 RPM unit. Check the delivered unit and actual speed before converting a time command into a turn estimate. |
| One 47 kΩ resistor | Purchased and used. The earlier four-resistor suggestion is obsolete. |
| Capacitors | Identified 100 µF, 63 V electrolytic. Confirm disc marking 104 or obtain a known 100 nF ceramic. |
| Phone, ultrasonic and haptics | Galaxy A55 powered the bare ESP32 over USB in an earlier check. Combined phone load, ultrasonic and a separate grip vibration module are unverified. |

1. Verify VL53L5CX zones against a matte target, then map printed rows and columns to the mounting orientation.
2. Measure the VL53L0X baseline on flat ground at the normal cane angle. Repeat while changing the tilt to quantify the baseline variation.
3. Secure motor, hub, fuse and wiring. Fit the planned capacitors and measure battery voltage at idle and while the wheel is driven. Measure actual direction, tip displacement and slip on the floor with the assembly secured before walking trials.
4. Update the decision schema for the swapped roles. Verify cloud ingestion using the recorded archive before streaming a live session.

The [older DRV8833 bench notes](AEGIS-DRV8833.md) document the earlier failed and diagnostic states. Their opening troubleshooting status predates the later successful motor test.
