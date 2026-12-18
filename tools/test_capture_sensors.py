"""Offline tests for the USB bench decoder. No hardware is required."""

import json
import unittest
from capture_sensors import BenchDecoder, summary


class DecoderTests(unittest.TestCase):
    def test_grid_order_and_missing(self):
        decoder = BenchDecoder()
        for line in ["L5CX mm", "241 266 -- 0", "248 272 295 322", "251 276 296 --"]:
            self.assertIsNone(decoder.feed(line))
        self.assertEqual(decoder.feed("257 277 295 --"), (
            "front", [241, 266, None, 0, 248, 272, 295, 322,
                      251, 276, 296, None, 257, 277, 295, None]
        ))

    def test_interrupted_grid(self):
        lines = ["L5CX mm", "1 2 3 4", "L0X mm=112 timeout=0"] + ["1 2 3 4"] * 3
        report = summary(lines)
        self.assertEqual(report["front"]["frames"], 0)
        self.assertEqual(report["down"]["median_mm"], 112)

    def test_unknown_and_timeout(self):
        report = summary(["L5CX mm"] + ["-- 0 -- --"] * 4 + [
            "L0X mm=8190 timeout=1", "L0X mm=0 timeout=0",
        ])
        self.assertEqual(report["front"]["missing"], 12)
        self.assertEqual(report["front"]["zero"], 4)
        self.assertEqual(report["front"]["blank_frames"], 1)
        self.assertEqual(report["down"]["timeouts"], 1)
        self.assertIsNone(report["down"]["median_mm"])
        self.assertIsNone(report["front"]["median_mm"])

    def test_restart_after_bad_frame(self):
        report = summary(["L5CX mm", "1 2 3 4", "bad line", "L5CX mm"]
                         + ["100 200 -- 0"] * 4)
        self.assertEqual(report["front"]["frames"], 1)
        self.assertEqual(report["front"]["positive"], 8)
        self.assertEqual(report["front"]["median_mm"], 150)


class SarathiTests(unittest.TestCase):
    def test_sensor_records_only(self):
        grid = dict(schema=2, kind="vl53l5cx", shape=[4, 4], order="serial_row_major",
                    raw_mm=[240, 320, 0, None] * 4, signal_per_spad=[101] * 16)
        floor = dict(schema=2, kind="vl53l0x", raw_mm=687, timeout=False)
        report = summary(map(json.dumps, [
            grid, floor, dict(floor, timeout=True, raw_mm=8190), dict(floor, raw_mm=8190),
            dict(grid, kind="decision"), dict(grid, schema=1),
            dict(grid, raw_mm=[240]), dict(grid, order="unknown")
        ]))
        self.assertEqual(report["down"]["median_mm"], 687)
        self.assertEqual(report["down"]["out_of_range"], 1)
        self.assertEqual(report["down"]["timeouts"], 1)
        self.assertEqual(report["front"]["frames"], 1)
        self.assertEqual(report["front"]["positive"], 8)
        self.assertEqual(report["front"]["missing"], 4)
        self.assertEqual(report["front"]["zero"], 4)

    def test_json_interrupts_partial_text_grid(self):
        report = summary(["L5CX mm", "123 234 345 456", "{bad data"] + ["1 2 3 4"] * 3)
        self.assertEqual(report["front"]["frames"], 0)


if __name__ == "__main__":
    unittest.main()
