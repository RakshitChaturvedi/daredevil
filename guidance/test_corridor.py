import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "src"))

from engine import decide
from scenarios import inputs


def frame(at, *, yaw=0, columns=(2200, 2200, 2200, 2200), blocked=None):
    sample, camera = inputs(yaw, at, columns)
    sample.update(corridor=True, orientation_available=True, arrival_only=True)
    if blocked is not None:
        camera["blocked"] = blocked
    return sample, camera


class CorridorTest(unittest.TestCase):
    def step(self, at, prior=(), **kwargs):
        sample, camera = frame(at, **kwargs)
        cue, state = decide(sample, camera, list(prior), at + 10)
        self.assertEqual(cue["action"], "HOLD")
        self.assertIsNone(cue["turn_deg"])
        return cue, state

    def test_ahead_needs_two_camera_frames(self):
        first, state = self.step(10000)
        self.assertEqual(first["reason"], "corridor_confirming")
        sample, old_camera = frame(10000)
        sample, _ = frame(10350)
        repeat, state = decide(sample, old_camera, state, 10360)
        self.assertNotIn("corridor", repeat)
        confirmed, _ = self.step(10700, state)
        self.assertEqual(confirmed["reason"], "ahead_observed")
        self.assertEqual(confirmed["corridor"]["turn_deg"], 0)

    def test_left_obstacle_right_opening(self):
        kwargs = dict(columns=(800, 850, 2200, 2100), blocked=[True, True, False, False])
        _, state = self.step(10000, **kwargs)
        cue, _ = self.step(10500, state, **kwargs)
        self.assertEqual(cue["reason"], "side_observed")
        self.assertEqual(cue["corridor"]["turn_deg"], 15)
        self.assertEqual(cue["corridor"]["motor_preview"], "REV")

    def test_right_obstacle_left_opening(self):
        kwargs = dict(columns=(2100, 2200, 850, 800), blocked=[False, False, True, True])
        _, state = self.step(10000, **kwargs)
        cue, _ = self.step(10500, state, **kwargs)
        self.assertEqual(cue["corridor"]["turn_deg"], -15)
        self.assertEqual(cue["corridor"]["motor_preview"], "FWD")

    def test_context_uses_central_camera_boxes_without_counting_people(self):
        sample, camera = frame(10000, columns=(650, 700, 2200, 2200),
                               blocked=[True, True, False, False])
        camera["objects"] = [
            {"name": "Person", "left": .1, "right": .45},
            {"name": "Man", "left": .1, "right": .45},
        ]
        cue, _ = decide(sample, camera, [], 10010)
        self.assertEqual(cue["corridor_context"], {"cause": "person_ahead", "front_mm": 700})
        camera["objects"] = [{"name": "Person", "left": 0, "right": .2},
                             {"name": "Chair", "left": .3, "right": .45}]
        cue, _ = decide(sample, camera, [], 10010)
        self.assertEqual(cue["corridor_context"]["cause"], "chair_ahead")
        camera["objects"] = []
        cue, _ = decide(sample, camera, [], 10010)
        self.assertEqual(cue["corridor_context"]["cause"], "range_ahead")

    def test_saved_heading_correction_across_north(self):
        _, state = self.step(10000, yaw=359)
        _, state = self.step(10400, state, yaw=359)
        cue, state = self.step(10800, state, yaw=7)
        self.assertNotIn("corridor", cue)
        cue, _ = self.step(11200, state, yaw=7)
        self.assertEqual(cue["corridor"]["turn_deg"], -8)
        self.assertEqual(cue["corridor"]["bearing_deg"], 359)

    def test_unknown_lane_is_not_an_opening(self):
        packet, camera = frame(10000, columns=(800, 850, 2200, 2100))
        packet["front"]["raw_mm"][2] = None
        cue, state = decide(packet, camera, [], 10010)
        self.assertEqual(cue["reason"], "corridor_blocked")
        self.assertNotIn("corridor", cue)
        self.assertNotIn("lane", state[-1])

    def test_partial_chair_view_can_only_request_a_scan(self):
        packet, camera = frame(10000, columns=(2000, 800, 750, 850),
                               blocked=[False, True, True, True])
        camera["objects"] = [{"name": "Chair", "left": .28, "right": .95}]
        cue, _ = decide(packet, camera, [], 10010)
        self.assertEqual(cue["action"], "HOLD")
        self.assertEqual(cue["corridor_context"]["cause"], "chair_ahead")
        self.assertNotIn("corridor", cue)
        self.assertEqual(cue["scan_turn_deg"], -15)

    def test_camera_region_without_near_range_does_not_steer(self):
        history = []
        for at in (10000, 10500):
            packet, camera = frame(at, yaw=359, blocked=[True, True, False, False])
            camera["objects"] = [{"name": "Chair", "left": .05, "right": .45}]
            cue, history = decide(packet, camera, history, at + 10)
        self.assertEqual(cue["path_state"], "open")
        self.assertEqual(cue["corridor"]["turn_deg"], 0)

    def test_near_region_spanning_adjacent_column_makes_side_uncertain(self):
        packet, camera = frame(10000, columns=(850, 800, 2300, 2200))
        camera["objects"] = [{"name": "Chair", "left": .28, "right": .69}]
        cue, _ = decide(packet, camera, [], 10010)
        self.assertEqual(cue["corridor_evidence"]["lane_states"], ["blocked", "blocked", "uncertain"])
        self.assertNotIn("corridor", cue)

    def test_heading_persists_through_an_unknown_view_and_can_be_reset(self):
        _, state = self.step(10000, yaw=359)
        packet, camera = frame(10400, yaw=25)
        cue, state = decide(packet, None, state, 10410)
        self.assertEqual(cue["path_state"], "uncertain")
        cue, state = decide(packet, camera, state, 10410)
        self.assertEqual(cue["reason"], "route_needs_rescan")
        packet["intended_heading_deg"] = 25
        cue, _ = decide(packet, camera, state, 10410)
        self.assertEqual(cue["reason"], "corridor_confirming")
        self.assertEqual(cue["corridor_evidence"]["intended_bearing_deg"], 25)

    def test_floor_camera_and_orientation_veto(self):
        cases = [
            (lambda packet, camera: packet["floor"].update(raw_mm=1350), "possible_drop"),
            (lambda packet, camera: packet.update(orientation_available=False), "orientation_unknown"),
            (lambda packet, camera: camera.update(yaw_deg=15), "camera_misaligned"),
            (lambda packet, camera: camera.update(problem="unlocated_hazard"), "unlocated_hazard"),
            (lambda packet, camera: camera.update(at_ms=8000), "stale_vision"),
        ]
        for change, expected in cases:
            sample, camera = frame(10000)
            change(sample, camera)
            cue, state = decide(sample, camera, [], 10010)
            self.assertEqual(cue["reason"], expected)
            self.assertNotIn("corridor", cue)
            self.assertFalse(state)


if __name__ == "__main__":
    unittest.main()
