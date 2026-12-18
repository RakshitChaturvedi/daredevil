"""Record AEGIS_Bench USB output without flashing or sending actuator commands.

Disconnect the motor battery first. Requires pyserial 3.5.
Run without arguments to list USB ports. Use the ESP32-S3 Serial/JTAG port:

    python tools/capture_sensors.py COM11 --mode status --seconds 3
    python tools/capture_sensors.py COM11 --mode init --seconds 20
    python tools/capture_sensors.py COM11 --label flat-floor

Use init once after boot. The default mode just listens to an existing stream.
"""

import argparse
import json
import re
import time
from datetime import datetime, timezone
from pathlib import Path
from statistics import median

import serial
from serial.tools import list_ports


COMMANDS = {"listen": b"", "status": b"?\n", "init": b"i\n"}


class BenchDecoder:
    """Decode a complete 4 x 4 frame or a single lower range from AEGIS_Bench."""

    def __init__(self):
        self.rows = None

    def feed(self, line):
        if line == "L5CX mm":
            self.rows = []
            return None
        match = re.fullmatch(r"L0X mm=(\d+) timeout=(\d+)", line)
        if match:
            self.rows = None
            return "down", None if int(match[2]) else int(match[1])
        if self.rows is not None:
            fields = line.split()
            if len(fields) != 4 or not all(x == "--" or x.isdecimal() for x in fields):
                self.rows = None  # never shift partial rows into another frame
                return None
            self.rows.extend(None if x == "--" else int(x) for x in fields)
            if len(self.rows) == 16:
                frame, self.rows = self.rows, None
                return "front", frame
        return None


def summary(lines):
    """Count reported values, never infer a clear path or extrapolate absent zones."""
    down = []
    timeouts = 0
    grids = []
    decoder = BenchDecoder()
    for line in lines:
        event = decoder.feed(line)
        if event is None:
            continue
        kind, value = event
        if kind == "front":
            grids.append(value)
        elif value is None:
            timeouts += 1
        else:
            down.append(value)

    def stats(values):
        positive = [x for x in values if x is not None and x > 0]
        return dict(positive=len(positive), missing=values.count(None), zero=values.count(0),
                    min_mm=min(positive, default=None), max_mm=max(positive, default=None),
                    median_mm=median(positive) if positive else None)

    return {
        "front": dict(frames=len(grids), blank_frames=sum(not any(g) for g in grids),
                      **stats([x for g in grids for x in g])),
        "down": dict(timeouts=timeouts, **stats(down)),
    }


def capture(port, mode, seconds, label):
    logs = Path(__file__).resolve().parent / "logs"
    logs.mkdir(exist_ok=True)
    session = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S_%fZ")
    path = logs / f"sensors-{session}.jsonl"
    link = serial.Serial(baudrate=115200, timeout=0.25, write_timeout=1)
    link.port = port
    link.rts = False
    link.dtr = True
    with link, path.open("x", encoding="utf-8") as out:
        print(f"Recording to {path}", flush=True)
        meta = dict(session=session, port=port, label=label, mode=mode,
                    front="VL53L5CX 4x4 IO8/9", down="VL53L0X IO1/2")
        print(json.dumps(meta), file=out, flush=True)
        time.sleep(0.4)
        # A reopened USB console can deliver buffered lines from the previous test.
        link.reset_input_buffer()
        if COMMANDS[mode]:
            link.write(COMMANDS[mode])
        end = time.monotonic() + seconds
        pending = bytearray()
        while time.monotonic() < end:
            pending.extend(link.read_until(size=1024))
            if not pending.endswith(b"\n") and len(pending) < 4096:
                continue
            if not pending.endswith(b"\n"):
                print(json.dumps(dict(partial=pending.decode(errors="replace"))), file=out)
                pending.clear()
                continue
            line = pending.decode("utf-8", errors="replace").rstrip("\r\n")
            record = dict(received_utc=datetime.now(timezone.utc).isoformat(), line=line)
            print(json.dumps(record), file=out, flush=True)
            print(line, flush=True)
            pending.clear()
        if pending:
            print(json.dumps(dict(partial=pending.decode("utf-8", errors="replace"))), file=out)
    if mode != "status":
        with path.open(encoding="utf-8") as records:
            print(json.dumps(summary(json.loads(row).get("line", "") for row in records)))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("port", nargs="?")
    parser.add_argument("--mode", choices=COMMANDS, default="listen")
    parser.add_argument("--seconds", type=int, default=10)
    parser.add_argument("--label", default="bench")
    args = parser.parse_args()
    ports = [p for p in list_ports.comports() if p.vid is not None]
    if not args.port:
        for p in ports:
            print(f"{p.device}  {p.description}  {p.vid:04X}:{p.pid:04X}")
        if not ports:
            print("No USB serial ports detected.")
        return
    if not any(p.device == args.port and (p.vid, p.pid) == (0x303A, 0x1001) for p in ports):
        parser.error("Select the Espressif native USB Serial/JTAG port.")
    if args.seconds <= 0:
        parser.error("Duration must be positive.")
    try:
        capture(args.port, args.mode, args.seconds, args.label)
    except serial.SerialException as exc:
        parser.exit(1, f"USB error on {args.port}: {exc}\n")


if __name__ == "__main__":
    main()
