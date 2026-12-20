# Hardware and firmware

![Cane shaft on the bench with mounted boards, breadboard, jumper wires and a loose omni wheel](images/prototype-bench.jpeg)

*Prototype during assembly. The wheel is beside the shaft in this photograph.*

## Two-sensor USB bench

The ESP32-S3 reads a forward VL53L5CX in 4 × 4 mode and a downward VL53L0X. The downward measurement is the range along the beam. With the cane stationary, capture the clear-floor baseline at the intended mounting angle before interpreting a change. A shorter reading can also come from an obstacle crossing the beam.

![Earlier Sarathi schematic showing two optical sensors on separate buses and a separate battery supply for the DRV8833 and N20 motor](images/two-sensor-circuit.jpeg)

*Original two-sensor drawing, labeled Sarathi. It illustrates the prototype layout. Use the firmware target and board pin names to check connections. The connected target adds sonar and interlocks that are absent here.*

| Interface | ESP32-S3 signals |
| --- | --- |
| Forward VL53L5CX | SDA GPIO8, SCL GPIO9 |
| Downward VL53L0X | SDA GPIO1, SCL GPIO2 |
| DRV8833 channel A in lateral/connected builds | GPIO4 and GPIO5 |
| Connected build only, ultrasonic range | GPIO12 trigger, GPIO13 echo through a 3.3 V-compatible interface |
| Lateral/connected interlocks | GPIO7 stop contact, GPIO10 external fault input |

Keep the motor battery disconnected during sensor bring-up. The motor has a separate battery supply and the control circuit uses a common ground. Verify sensor orientation by moving a target across the field and checking which columns change. Inspect floor readings before connecting any motor fixture. [Firmware guide](../engine/README.md) · [Bench interlocks](../engine/LATERAL.md) · [Connected wiring](../ble_comm/README.md)

## Choose the firmware before connecting a client

| PlatformIO environment | Intended use |
| --- | --- |
| `uart` / `native` | Observation firmware with different USB serial configurations |
| `lateral` | Local lateral steering bench with serial heartbeat |
| `connected` | Three-sensor bench with BLE heartbeat and stop |
| `motor_pulse` | Dedicated supervised motor fixture |

From `engine/`, use `pio run -e connected` to compile the connected firmware. This command only builds the image. The phone rehearsal needs no firmware. Consult the [build environments](../engine/platformio.ini) and the [fixture runbook](../guidance/PHONE.md) before selecting a target for a physical test.
