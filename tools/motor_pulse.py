"""Announce Stop and request one pulse from the attended stand fixture."""

import argparse
import re
import subprocess
from time import monotonic, sleep

import serial
from serial.tools.list_ports import comports

READY = re.compile(rb"SARATHI_PULSE_V2 ready=1 used=0 duration_ms=([0-9]+) duty=([0-9]+)")


def response(port, prefixes, seconds=2):
    deadline = monotonic() + seconds
    while monotonic() < deadline:
        line = port.readline().strip()
        if line.startswith(prefixes):
            return line
    raise RuntimeError("The one-shot fixture firmware did not reply.")


def require_ready(port):
    port.write(b"?\n")
    status = response(port, (b"SARATHI_PULSE_V2 ",))
    match = READY.fullmatch(status)
    if not match:
        raise RuntimeError(status.decode("ascii", errors="replace"))
    duration, duty = map(int, match.groups())
    if not 1 <= duty <= 255 or not 1 <= duration <= (200 if duty > 64 else 500):
        raise RuntimeError("Pulse exceeds the bench time or duty limit.")
    return duration, duty


def run(device):
    if not any(p.device == device and (p.vid, p.pid) == (0x303A, 0x1001) for p in comports()):
        raise RuntimeError("Connect the ESP32-S3 native USB port to this laptop.")
    port = serial.Serial(baudrate=115200, timeout=.2, write_timeout=.3)
    port.port = device
    port.dtr = False
    port.rts = False
    port.open()
    try:
        pulse = require_ready(port)
        pulse_ms, duty = pulse
        print(f"Prepared one {pulse_ms} ms pulse at duty {duty}/255.")
        if input("Guarded stand, independent motor cutoff ready, area clear. Type PULSE to confirm: ") != "PULSE":
            return
        subprocess.run(["powershell.exe", "-NoProfile", "-Command",
                        "Add-Type -AssemblyName System.Speech\n"
                        "$voice = New-Object System.Speech.Synthesis.SpeechSynthesizer\n"
                        "$voice.Speak('Stop.')"], check=True, timeout=8)
        if require_ready(port) != pulse:
            raise RuntimeError("Pulse settings changed before the test.")
        try:
            port.write(b"PULSE_ONCE\n")
            result = response(port, (b"PULSE_REQUESTED", b"REFUSED"))
            if result == b"REFUSED":
                raise RuntimeError("Firmware refused the pulse.")
            print(f"One {pulse_ms} ms pulse requested. Observe the wheel to confirm motion.")
            sleep(pulse_ms / 1000 + .03)
        finally:
            port.write(b"!\n")
    finally:
        port.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("port", help="ESP32-S3 native USB COM port")
    args = parser.parse_args()
    try:
        run(args.port)
    except (OSError, RuntimeError, subprocess.SubprocessError) as exc:
        parser.exit(1, str(exc) + "\n")
