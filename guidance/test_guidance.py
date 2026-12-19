import itertools
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent / "src"))
from engine import decide, delta
from scenarios import inputs, replay
from vision import summarize


class TestGuidance(unittest.TestCase):
    def test_scenes(self):
        for scene, action, turn in [
            ("hall", "FORWARD", 0), ("chair", "POINT", 15), ("box", "POINT", -15),
            ("sweep", "POINT", -120), ("conflict", "HOLD", None),
            ("drift", "POINT", -12), ("drift_blocked", "HOLD", None),
            ("dark", "HOLD", None), ("lost", "HOLD", None),
            ("drop", "HOLD", None), ("step", "HOLD", None)
        ]:
            for yaw in range(360):
                result = replay(dict(scene=scene, yaw=yaw))
                cue = result["cue"]
                self.assertEqual((cue["action"], cue["turn_deg"]), (action, turn))
                if turn is None:
                    self.assertIsNone(cue["bearing_deg"])
                    self.assertEqual(cue["expires_ms"], 0)
                else:
                    self.assertEqual(cue["bearing_deg"], (yaw+turn) % 360)
                    self.assertEqual(delta(cue["bearing_deg"], yaw), turn)
                if action == "FORWARD":
                    self.assertEqual(result["trace"], ["HOLD", "FORWARD"])

    def test_all_column_combinations(self):
        for distances in itertools.product([700, 2100], repeat=4):
            for blocked in itertools.product([False, True], repeat=4):
                valid = [d >= 1500 and not b for d, b in zip(distances, blocked)]
                openings = [a and b for a, b in zip(valid, valid[1:])]
                history = []
                for at in (15000, 15400):
                    packet, frame = inputs(5, at, distances)
                    frame["blocked"] = list(blocked)
                    cue, history = decide(packet, frame, history, at+80)
                expected = "FORWARD" if openings[1] else "POINT" if any(openings) else "HOLD"
                self.assertEqual(cue["action"], expected)
                if expected != "HOLD":
                    self.assertTrue(openings[1 + cue["turn_deg"] // 15])

    def test_bad_input_cancels_prior_clearance(self):
        for field in [None, True, 0, -1, 4001, 300, float("nan")]:
            for idx in range(16):
                packet, frame = inputs(0, 5000, [2000]*4)
                packet["front"]["raw_mm"][idx] = field
                cue, history = decide(packet, frame, [{"at": 4700}], 5050)
                self.assertEqual(cue["action"], "HOLD")
                self.assertFalse(history)

    def test_sensor_and_camera_gates(self):
        for bad in [
            lambda s, c: s.update(yaw_deg=float("nan")),
            lambda s, c: s.update(aligned=False),
            lambda s, c: s.update(baseline_mm=None),
            lambda s, c: s["floor"].update(timeout=True),
            lambda s, c: s["floor"].update(raw_mm=950),
            lambda s, c: s["floor"].update(raw_mm=1250),
            lambda s, c: s["floor"].update(tick_ms=4800),
            lambda s, c: s["front"].update(session="another"),
            lambda s, c: s["front"].update(order="unknown"),
            lambda s, c: s.update(at_ms=4500),
            lambda s, c: s.update(at_ms=5100),
            lambda s, c: c.update(at_ms=3850),
            lambda s, c: c.update(yaw_deg=8),
            lambda s, c: c.update(blocked=[False, False, None, False]),
        ]:
            packet, frame = inputs(0, 5000, [700, 720, 2150, 2300])
            bad(packet, frame)
            cue, history = decide(packet, frame, [], 5050)
            self.assertEqual(cue["action"], "HOLD")
            self.assertFalse(history)

    def test_one_camera_frame_cannot_confirm_forward(self):
        packet, photo = inputs(359, 5000, [2000]*4)
        _, history = decide(packet, photo, [], 5010)
        packet, new = inputs(1, 5400, [2100]*4)
        self.assertEqual(decide(packet, photo, history, 5430)[0]["action"], "HOLD")
        self.assertEqual(decide(packet, new, history, 5430)[0]["action"], "FORWARD")

    def test_sweep_expires_and_cannot_override_terrain(self):
        _, history = decide(*inputs(100, 4000, [2100]*4), [], 4010)
        for at, floor in [(12000, 1100), (4300, 1400)]:
            cue, _ = decide(*inputs(0, at, [820]*4, floor), history, at+50)
            self.assertEqual(cue["action"], "HOLD")

    def test_faster_sensor_stream_still_checks_each_reading(self):
        history = []
        for at in (5000, 5300, 5600, 5900, 6200, 6500):
            packet, image = inputs(0, at, [2100]*4)
            if at <= 5300:
                newest = image
            cue, history = decide(packet, newest, history, at+20)
            self.assertEqual(cue["action"], "FORWARD" if 5300 <= at < 6500 else "HOLD")
            if at == 5600:
                packet["floor"]["raw_mm"] += 200
                self.assertEqual(decide(packet, newest, history, at+21)[0]["reason"], "possible_drop")

    def test_clipped_box_and_invalid_camera_results(self):
        box = dict(Left=-0.1, Top=0, Width=0.35, Height=0.4)
        label = dict(Name="Person", Confidence=98, Instances=[dict(Confidence=81, BoundingBox=box)])
        data = dict(Labels=[label], ImageProperties=dict(Quality=dict(Brightness=60, Sharpness=85)))
        self.assertEqual(summarize(data, 123, 0)["blocked"], [True, False, False, False])
        box["Width"] = -1
        self.assertEqual(summarize(data, 123, 0)["problem"], "vision_unknown")
        label["Instances"] = []
        self.assertEqual(summarize(data, 123, 0)["problem"], "unlocated_hazard")
        self.assertEqual(summarize({}, 123, 0)["problem"], "vision_unknown")


if __name__ == "__main__":
    unittest.main()
