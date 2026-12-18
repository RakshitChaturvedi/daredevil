# Sarathi sensor tools

These laptop tools read [Sarathi schema 2](../engine/README.md) or the earlier AEGIS_Bench text stream. The forward VL53L5CX provides a 4 × 4 array of distances. The downward VL53L0X provides one range along its beam. The firmware is a separate prerequisite.

## Set up on Windows

From the repository root, use Python 3 with Tk support and run the following commands.

```powershell
python -m venv tools\.venv
.\tools\.venv\Scripts\python.exe -m pip install pyserial==3.5
.\tools\.venv\Scripts\python.exe -m unittest discover -s tools -p "test_*.py"
```

The tests run offline without a connected board.

## Capture a session

Disconnect motor power for bench tests. Connect the ESP32-S3 to the laptop with a USB data cable and close any serial monitor. List USB devices, then substitute your board’s port for COM11. The [Sarathi observation firmware](../engine/src/main.cpp) starts streaming on boot. The default mode only listens.

```powershell
.\tools\.venv\Scripts\python.exe tools\capture_sensors.py
.\tools\.venv\Scripts\python.exe tools\capture_sensors.py COM11 --seconds 20 --label flat-floor
```

The default speed is 115200 baud. For a 460800 baud firmware build, add `--baud 460800` to both the capture and viewer commands. Only raw VL53L0X and VL53L5CX records contribute to the range report. The JSONL files under `tools/logs/` preserve all serial lines with host receipt times. Missing ranges, timeouts and zeros give no evidence of free space.

### Earlier AEGIS_Bench sketch only

For the original bench sketch, use native USB Serial/JTAG at 115200 baud. Check status and initialize once after boot before capturing a session.

```powershell
.\tools\.venv\Scripts\python.exe tools\capture_sensors.py COM11 --mode status --seconds 3
.\tools\.venv\Scripts\python.exe tools\capture_sensors.py COM11 --mode init --seconds 15
```

## Live display

After capture finishes, open `tools\view_sensors.cmd` for a single native USB device or run `.\tools\.venv\Scripts\python.exe tools\sensor_view.py COM11`. Close the display before using the port again. It sends no motor commands. Rotation and mirroring affect only the display.

The colors group distances for bench inspection. Test the grid orientation with a known target and measure a new floor baseline after any mount change. Keep pre-correction data separate from calibration measurements.
