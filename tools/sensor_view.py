"""Local read-only Sarathi and AEGIS_Bench range display. Run after initializing the sensors.

    python tools/sensor_view.py COM11

Close the display to release the serial port before starting a capture.
"""

import argparse
from collections import deque
from statistics import median
import time
import tkinter as tk
from tkinter import messagebox

import serial
from serial.tools import list_ports

from capture_sensors import BenchDecoder, NATIVE_USB, in_range


BG, PANEL, UNKNOWN = "#091521", "#122434", "#213544"
INK, DIM, MINT = "#f2f7fb", "#aec3d2", "#70dfcb"
RANGES = [(400, "#ffaf72", "<40 cm"), (800, "#a3d6fb", "40–79.9"),
          (float("inf"), "#396998", "80+ cm")]
WINDOW = 20


def tile(mm):
    if not in_range(mm):
        return "—", UNKNOWN, DIM
    fill = next(color for edge, color, _ in RANGES if mm < edge)
    return f"{mm / 10:.1f}", fill, BG if mm < 800 else INK


class View:
    def __init__(self, root, port):
        root.title("Sarathi  /  Sensor view")
        root.geometry("912x558")
        root.minsize(760, 500)
        self.canvas = tk.Canvas(root, bg=BG, highlightthickness=0)
        self.canvas.pack(fill="both", expand=True)
        self.port = port
        self.samples = deque(maxlen=256)
        self.grid = [None] * 16
        self.last = {"front": -float("inf"), "down": -float("inf")}
        self.decoder = BenchDecoder()
        self.buffer = bytearray()
        self.error = None
        self.order = list(range(16))
        bar = tk.Frame(root, bg=PANEL)
        bar.pack(side="bottom", fill="x", before=self.canvas)
        tk.Label(bar, text="Adjust display only", font=("Segoe UI", -14), bg=PANEL,
                 fg=DIM).pack(side="left", padx=20)
        for label, action in [("Rotate 90°", "rotate"), ("Mirror left/right", "mirror"),
                              ("Raw order", "reset")]:
            tk.Button(bar, text=label, command=lambda a=action: self.orient(a),
                      font=("Segoe UI", -14), bg=UNKNOWN, fg=INK, activebackground=MINT,
                      activeforeground=BG, relief="flat", padx=12, pady=5).pack(
                          side="left", padx=4, pady=8)

    def orient(self, action):
        if action == "rotate":
            self.order = [self.order[(3 - c) * 4 + r] for r in range(4) for c in range(4)]
        elif action == "mirror":
            self.order = [self.order[i ^ 3] for i in range(16)]
        else:
            self.order = list(range(16))

    def receive(self, data, now):
        self.buffer.extend(data)
        while b"\n" in self.buffer:
            line, _, self.buffer = self.buffer.partition(b"\n")
            event = self.decoder.feed(line.decode("ascii", "replace").strip())
            if event:
                kind, value = event
                self.last[kind] = now
                if kind == "front":
                    self.grid = value
                else:
                    self.samples.append((now, value if in_range(value) else None))
        if len(self.buffer) > 4096:
            self.buffer.clear()
            self.decoder = BenchDecoder()

    def draw(self, now):
        c = self.canvas
        c.delete("all")
        w, h = c.winfo_width(), c.winfo_height()
        if w < 300:
            return

        def text(x, y, label, size=14, color=INK, anchor="w", weight="normal"):
            c.create_text(x, y, text=label, anchor=anchor, fill=color,
                          font=("Segoe UI", -size, weight))

        def rect(x, y, right, bottom, color):
            c.create_rectangle(x, y, right, bottom, fill=color, outline="")

        while self.samples and now - self.samples[0][0] > WINDOW:
            self.samples.popleft()
        front_ok = not self.error and now - self.last["front"] < 2.5
        down_ok = not self.error and now - self.last["down"] < 1.5
        grid = self.grid if front_ok else [None] * 16
        current = self.samples[-1][1] if self.samples and down_ok else None
        text(24, 32, "Sarathi   /   Sensor view", 20, weight="bold")
        status = self.error or ("Receiving" if front_ok and down_ok else "Waiting for fresh data")
        c.winfo_toplevel().title(f"Sarathi  /  Sensor view  ·  {self.port}  ·  {status}")
        text(w - 24, 32, f"{self.port}    •    {status}    /    Read only",
             14, MINT if front_ok and down_ok else RANGES[0][1], "e")

        split = int(w * 0.57)
        rect(20, 62, split - 6, h - 56, PANEL)
        rect(split + 6, 62, w - 20, h - 56, PANEL)
        text(40, 90, "Forward   /   cm", 18, weight="bold")
        count = sum(map(in_range, grid))
        text(split - 24, 90, f"{count} of 16 zones" if front_ok else "No fresh grid", 14, DIM, "e")
        order = "Raw order" if self.order == list(range(16)) else "Adjusted view"
        text(40, 116, f"VL53L5CX   •   {order}, orientation unverified", 13, DIM)
        dx, dy = (split - 60) / 4, (h - 239) / 4
        for i, index in enumerate(self.order):
            x, y = 40 + dx * (i % 4), 140 + dy * (i // 4)
            label, fill, color = tile(grid[index])
            rect(x, y, x + dx - 6, y + dy - 6, fill)
            text(x + (dx - 6) / 2, y + (dy - 6) / 2, label,
                 min(30, int(dx * .23)), color, "center", "bold")
        for i, (_, color, label) in enumerate(RANGES + [(None, UNKNOWN, "Unknown")]):
            x = 40 + dx * i
            rect(x, h - 87, x + 10, h - 77, color)
            text(x + 14, h - 82, label, 12, DIM)

        left, right = split + 28, w - 42
        text(left, 90, "Downward", 18, weight="bold")
        text(left, 116, "VL53L0X   •   Distance along the beam", 13, DIM)
        text(left, 170, f"{current / 10:.1f} cm" if current else "Unknown", 38, MINT, weight="bold")
        values = [mm for _, mm in self.samples if mm]
        note = f"Median   {median(values)/10:.1f} cm" if values else "Waiting for readings"
        text(left, 219, note, 16)
        text(left, 249, "Last 20 seconds", 13, DIM)
        if values:
            low, high = max(0, min(values) - 5), max(values) + 5
            x0, top, bottom = left + 48, 280, h - 120
            for val, y in [(low, bottom), (high, top)]:
                text(x0 - 8, y, f"{val/10:.1f}", 12, DIM, "e")
                c.create_line(x0, y, right, y, fill=UNKNOWN)
            prev = None
            for t, val in self.samples:
                if not val:
                    prev = None
                    continue
                x = right - (now - t) / WINDOW * (right - x0)
                y = bottom - (val - low) / (high - low) * (bottom - top)
                if prev and t - prev[2] < 1.5:
                    c.create_line(*prev[:2], x, y, width=2, fill=MINT)
                c.create_oval(x-2, y-2, x+2, y+2, fill=MINT, outline="")
                prev = (x, y, t)
            text(x0, bottom + 20, "−20 s", 12, DIM)
            text(right, bottom + 20, "Now", 12, DIM, "e")
        text(24, h - 28, "Bench test only    /    Missing readings are unknown. Floor distance is unverified.", 14, DIM)

    def poll(self, link):
        now = time.monotonic()
        try:
            self.receive(link.read(4096), now)
        except (serial.SerialException, OSError):
            self.error = "Disconnected"
        self.draw(now)
        if not self.error:
            self.canvas.after(100, self.poll, link)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("port", nargs="?")
    parser.add_argument("--baud", type=int, choices=(115200, 460800), default=115200)
    args = parser.parse_args()
    root = tk.Tk()
    root.withdraw()
    ports = [p.device for p in list_ports.comports()
             if p.vid is not None and
             (p.device == args.port if args.port else (p.vid, p.pid) == NATIVE_USB)]
    if len(ports) != 1:
        messagebox.showerror("Sarathi", "Connect one ESP32-S3 USB Serial/JTAG device or specify its COM port.")
        return
    link = serial.Serial(baudrate=args.baud, timeout=0)
    link.port, link.rts, link.dtr = ports[0], False, True
    try:
        with link:
            link.reset_input_buffer()
            view = View(root, ports[0])
            root.deiconify()
            view.poll(link)
            root.mainloop()
    except serial.SerialException as exc:
        messagebox.showerror("Sarathi", f"Close other serial monitors and try again.\n{exc}")


if __name__ == "__main__":
    main()
