"""Exercise live display input without a window or a serial device."""

from collections import deque
import json
import unittest

from capture_sensors import BenchDecoder
from sensor_view import View, tile


class ViewTests(unittest.TestCase):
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

    def test_grid_adjustments(self):
        self.view.orient("mirror")
        self.assertEqual(self.view.order[:4], [3, 2, 1, 0])
        self.view.orient("reset")
        self.view.orient("rotate")
        self.assertEqual(self.view.order[:4], [12, 8, 4, 0])
        for _ in range(3):
            self.view.orient("rotate")
        self.assertEqual(self.view.order, list(range(16)))
