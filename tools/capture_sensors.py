"""Record Sarathi schema 2 JSON or plain-text sensor readings without sending actuator commands.

Disconnect the motor battery first. Requires pyserial 3.5.
Run without arguments to list USB ports. Schema 2 streams automatically.

    python tools/capture_sensors.py COM11 --label flat-floor

Use status/init only with plain-text firmware that accepts ? and i over native USB Serial/JTAG.

    python tools/capture_sensors.py COM11 --mode status --seconds 3
    python tools/capture_sensors.py COM11 --mode init --seconds 20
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
NATIVE_USB = (0x303A, 0x1001)


def in_range(mm):
    return mm is not None and 0 < mm <= 4000


def sensor_record(line):
    """Read only the two raw records emitted by engine/src/main.cpp."""
    try:
        data = json.loads(line)
    except (ValueError, RecursionError):
        return None
    if not isinstance(data, dict) or data.get("schema") != 2:
        return None
    raw = data.get("raw_mm")
    if data.get("kind") == "vl53l0x":
        if data.get("timeout") is True:
            return "down", None
        if data.get("timeout") is False and type(raw) is int:
            return "down", raw
    if (data.get("kind") == "vl53l5cx" and data.get("shape") == [4, 4]
            and data.get("order") == "serial_row_major"
            and isinstance(raw, list) and len(raw) == 16):
        # The engine has already replaced rejected target statuses with null.
        return "front", [v if type(v) is int else None for v in raw]
    return None


class BenchDecoder:
    """Decode a complete 4 x 4 frame or a single lower range from either firmware."""

    def __init__(self):
        self.rows = None

    def feed(self, line):
        if line.startswith("{"):
            self.rows = None
            return sensor_record(line)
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
        positive = [x for x in values if in_range(x)]
        return dict(positive=len(positive), missing=values.count(None), zero=values.count(0),
                    out_of_range=sum(x not in (None, 0) and not in_range(x) for x in values),
                    min_mm=min(positive, default=None), max_mm=max(positive, default=None),
                    median_mm=median(positive) if positive else None)

    return {
        "front": dict(frames=len(grids),
                      blank_frames=sum(not any(map(in_range, g)) for g in grids),
                      **stats([x for g in grids for x in g])),
        "down": dict(timeouts=timeouts, **stats(down)),
    }


def capture(port, mode, seconds, label, baud=115200):
    logs = Path(__file__).resolve().parent / "logs"
    logs.mkdir(exist_ok=True)
    session = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S_%fZ")
    path = logs / f"sensors-{session}.jsonl"
    link = serial.Serial(baudrate=baud, timeout=0.25, write_timeout=1)
    link.port = port
    link.rts = False
    link.dtr = True
    with link, path.open("x", encoding="utf-8") as out:
        print(f"Recording to {path}", flush=True)
        meta = dict(session=session, port=port, baud=baud, label=label, mode=mode,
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
    parser.add_argument("--baud", type=int, choices=(115200, 460800), default=115200)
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
    port = next((p for p in ports if p.device == args.port), None)
    if port is None:
        parser.error("Select a listed USB serial port.")
    if args.mode != "listen" and ((port.vid, port.pid) != NATIVE_USB or args.baud != 115200):
        parser.error("Commands require plain-text mode on native USB Serial/JTAG at 115200.")
    if args.seconds <= 0:
        parser.error("Duration must be positive.")
    try:
        capture(args.port, args.mode, args.seconds, args.label, args.baud)
    except serial.SerialException as exc:
        parser.exit(1, f"USB error on {args.port}: {exc}\n")


if __name__ == "__main__":
    main()
