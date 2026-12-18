# Sarathi sensor tools

These laptop tools read the output of the AEGIS_Bench sketch on an ESP32-S3 over native USB Serial/JTAG at 115200 baud. The forward VL53L5CX provides a 4 × 4 array of distances. The downward VL53L0X provides one range along its beam. The firmware is a separate prerequisite.

## Set up on Windows

From the repository root, use Python 3 with Tk support and run the following commands.

```powershell
python -m venv tools\.venv
.\tools\.venv\Scripts\python.exe -m pip install pyserial==3.5
.\tools\.venv\Scripts\python.exe -m unittest discover -s tools -p "test_*.py"
```

The tests run offline without a connected board.

## Capture a session

Disconnect motor power for bench tests. Connect the ESP32-S3 to the laptop with a USB data cable and close any serial monitor. List USB devices, then substitute the Espressif port for COM11 in these commands.

```powershell
.\tools\.venv\Scripts\python.exe tools\capture_sensors.py
.\tools\.venv\Scripts\python.exe tools\capture_sensors.py COM11 --mode status --seconds 3
.\tools\.venv\Scripts\python.exe tools\capture_sensors.py COM11 --mode init --seconds 15
.\tools\.venv\Scripts\python.exe tools\capture_sensors.py COM11 --seconds 20 --label flat-floor
```

Use init once after boot. The default mode only listens. Local JSONL files under `tools/logs/` contain host receipt times and serial lines. A timeout, zero or missing zone gives no evidence of free space. The report summarizes positive ranges and counts unavailable readings.

## Live display

After capture finishes, open `tools\view_sensors.cmd` or run `.\tools\.venv\Scripts\python.exe tools\sensor_view.py COM11`. Close the display before using the port again. It sends no motor commands. Rotation and mirroring affect only the display.

The colors group distances for bench inspection. Test the grid orientation with a known target and measure a new floor baseline after any mount change. Keep pre-correction data separate from calibration measurements.
