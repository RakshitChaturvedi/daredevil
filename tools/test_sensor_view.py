"""Exercise live display input without a window or a serial device."""

from collections import deque
import json
import unittest

from capture_sensors import BenchDecoder
from sensor_view import View, tile, wheel_check


class ViewTests(unittest.TestCase):
    def test_wheel_hold(self):
        for row, floor, period, why in [
            ([300, 300, 2000, 2000], 1100, 128, "under 35 cm"),
            ([800, 800, None, 2000], 1100, 128, "incomplete grid"),
            ([2000, 800, 800, 2000], 1100, 128, "neither side"),
            ([800, 800, 2000, 2000], None, 128, "floor unknown"),
            ([800, 800, 2000, 2000], 1100, 801, "faster frames"),
            ([None] * 4, None, None, "incomplete grid")
        ]:
            finding, _, _ = wheel_check(row * 4, floor, period)
            self.assertTrue(finding.startswith("HOLD"))
            self.assertIn(why, finding)

    def test_wheel_preview_uses_mounted_sides(self):
        data = b"L5CX mm\n" + b"2000 2000 800 800\n" * 4
        self.view.receive(data, 1)
        self.assertIsNone(self.view.period_ms)
        self.view.receive(data, 1.128)
        self.assertEqual(self.view.period_ms, 128)
        mounted = [self.view.grid[i] for i in self.view.order]
        finding, left, right = wheel_check(mounted, 1100, self.view.period_ms)
        self.assertEqual(finding, "More space on the right")
        self.assertIn("80.0 cm", left)
        self.assertIn("200.0 cm", right)
        self.assertEqual(wheel_check(mounted[::-1], 1100, 128)[0], "More space on the left")

    def setUp(self):
        self.view = View.__new__(View)
        self.view.samples = deque()
        self.view.buffer = bytearray()
        self.view.decoder = BenchDecoder()
        self.view.last = {}
        self.view.orient("reset")

    def test_chunked_input(self):
        data = b"L0X mm=104 timeout=0\r\nL5CX mm\r\n" + b"241 266 -- 0\r\n" * 4
        for start in range(0, len(data), 7):
            self.view.receive(data[start:start + 7], 5)
        self.assertEqual(self.view.grid, [241, 266, None, 0] * 4)
        self.assertEqual(self.view.samples[-1], (5, 104))
        self.assertEqual(tile(0), tile(None))

    def test_schema_two_stream(self):
        grid = dict(schema=2, kind="vl53l5cx", shape=[4, 4], order="serial_row_major",
                    raw_mm=[240, None, 0, 5000] * 4, signal_per_spad=[101] * 16)
        data = [dict(schema=2, kind="vl53l0x", raw_mm=690, timeout=False),
                grid, dict(schema=2, kind="decision", raw_mm=21)]
        buf = "".join(json.dumps(row) + "\n" for row in data).encode()
        for start in range(0, len(buf), 19):
            self.view.receive(buf[start:start + 19], 6)
        self.assertEqual(self.view.samples[-1], (6, 690))
        self.assertEqual(self.view.grid, grid["raw_mm"])
        self.assertEqual(tile(5000), tile(None))

    def test_mounted_view_both_formats(self):
        raw = list(range(101, 117))
        text = "L5CX mm\n" + "".join(" ".join(map(str, raw[i:i+4])) + "\n"
                                      for i in range(0, 16, 4))
        record = dict(schema=2, kind="vl53l5cx", shape=[4, 4],
                      order="serial_row_major", raw_mm=raw)
        for data in (text, json.dumps(record) + "\n"):
            self.view.grid = []
            self.view.receive(data.encode(), 5)
            self.assertEqual(self.view.grid, raw)
            self.assertEqual([self.view.grid[i] for i in self.view.order],
                             [116, 115, 114, 113, 112, 111, 110, 109,
                              108, 107, 106, 105, 104, 103, 102, 101])

    def test_grid_adjustments(self):
        self.view.orient("raw")
        self.view.orient("mirror")
        self.assertEqual(self.view.order[:4], [3, 2, 1, 0])
        self.view.orient("raw")
        self.view.orient("rotate")
        self.assertEqual(self.view.order[:4], [12, 8, 4, 0])
        for _ in range(3):
            self.view.orient("rotate")
        self.assertEqual(self.view.order, list(range(16)))
        self.view.orient("reset")
        self.assertEqual(self.view.order, list(range(15, -1, -1)))
