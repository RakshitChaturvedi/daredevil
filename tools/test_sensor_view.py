"""Exercise live display input without a window or a serial device."""

from collections import deque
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

    def test_grid_adjustments(self):
        self.view.orient("mirror")
        self.assertEqual(self.view.order[:4], [3, 2, 1, 0])
        self.view.orient("reset")
        self.view.orient("rotate")
        self.assertEqual(self.view.order[:4], [12, 8, 4, 0])
        for _ in range(3):
            self.view.orient("rotate")
        self.assertEqual(self.view.order, list(range(16)))
