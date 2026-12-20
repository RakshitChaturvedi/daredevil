"""Interactive local-only Android 11+ pairing and port forwarding helper."""

import argparse
import ipaddress
from pathlib import Path
import shutil
import subprocess
import sys
import time
import urllib.request

ROOT = Path(__file__).resolve().parent
DEFAULT_PORT = 8790


def find_adb():
    home = Path.home()
    for candidate in [shutil.which("adb"), ROOT / ".venv/platform-tools/adb.exe",
                      home / "AppData/Local/Android/Sdk/platform-tools/adb.exe",
                      home / "Downloads/platform-tools/adb.exe"]:
        if candidate and Path(candidate).is_file():
            return str(candidate)
    return None


def endpoint(text):
    host, sep, port = text.strip().rpartition(":")
    if not sep or not port.isdecimal() or not 1 <= int(port) <= 65535:
        raise ValueError("Use the IPv4 address and port shown by the phone.")
    ip = ipaddress.IPv4Address(host)
    if not ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_unspecified:
        raise ValueError("Use the phone's private Wi-Fi address.")
    return f"{ip}:{int(port)}"


def running(port=DEFAULT_PORT):
    url = f"http://127.0.0.1:{port}/"
    try:
        req = urllib.request.Request(url+"api/status", data=b"{}", headers={
            "Origin": url[:-1], "Content-Type": "application/json", "X-Sarathi": "bench"})
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        with opener.open(req,timeout=2) as res:
            return b"Local comparison" in res.read(512)
    except OSError:
        return False


def main(port=DEFAULT_PORT):
    adb = find_adb()
    if not adb:
        print("Get the Windows platform-tools ZIP from https://developer.android.com/tools/releases/platform-tools")
        print("Read Google's license, then extract the platform-tools folder into Downloads and run again.")
        return 1
    print("Use your own Android 11+ phone and computer on trusted Wi-Fi. Leave motor power off.")
    print("In Developer options open Wireless debugging, then Pair device with pairing code.")
    pair = input("Pairing IP:port (press Enter if this PC is already paired) > ").strip()
    if pair:
        subprocess.run([adb, "pair", endpoint(pair)], check=True)
    device = endpoint(input("IP:port on the MAIN Wireless debugging screen > "))
    subprocess.run([adb, "connect", device], check=True)
    server = None
    forwarded = False
    binding = f"tcp:{port}"
    try:
        subprocess.run([adb, "-s", device, "get-state"], check=True)
        if not running(port):
            server = subprocess.Popen([sys.executable, "-B", str(ROOT / "phone_server.py"),
                                       "--port", str(port)])
            for _ in range(30):
                if running(port):
                    break
                time.sleep(.2)
            else:
                raise RuntimeError(f"Local server did not start. Check Pillow installation and port {port}.")
        subprocess.run([adb, "-s", device, "reverse", "--no-rebind", binding, binding], check=True)
        forwarded = True
        print("Open in Android Chrome:", f"http://127.0.0.1:{port}/")
        print("Use Stop all on the page when finished. Turn off Wireless debugging after disconnecting.")
        input("Press Enter here to remove this forward and disconnect > ")
    finally:
        if forwarded:
            subprocess.run([adb, "-s", device, "reverse", "--remove", binding])
        subprocess.run([adb, "disconnect", device])
        if server is not None and server.poll() is None:
            server.terminate()
            server.wait(timeout=5)
    return 0


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=DEFAULT_PORT)
    args = parser.parse_args()
    if not 1 <= args.port <= 65535:
        parser.error("Use a port from 1 to 65535")
    try:
        sys.exit(main(args.port))
    except (EOFError, KeyboardInterrupt):
        sys.exit("Bench connection cancelled.")
    except (OSError, RuntimeError, ValueError, subprocess.CalledProcessError) as exc:
        sys.exit(str(exc))
