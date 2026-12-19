"""Local straight-segment recovery using timestamped relative position estimates."""
import math

from vision import number

LOOKAHEAD_M = 2.0
MAX_UNCERTAINTY_M = 0.8
RECOVERY_TOLERANCE_M = 0.45


def route_target(sample, now, delta):
    """Return the target bearing, or a hold reason for an unusable pose.

    x is metres right of the original line, y is metres along it. The
    reference heading is fixed at segment start by the position provider.
    """
    pose = sample.get("path_pose")
    if not isinstance(pose, dict) or pose.get("valid") is not True:
        return None, "path_tracking_unknown"
    at = pose.get("at_ms")
    x, y, yaw, uncertainty = (pose.get(k) for k in ("x_m", "y_m", "reference_yaw", "uncertainty_m"))
    if (type(at) is not int or not 0 <= now - at <= 550
            or abs(at - sample["at_ms"]) > 300
            or not all(map(number, (x, y, yaw, uncertainty)))
            or not 0 <= yaw < 360 or not 0 <= uncertainty <= MAX_UNCERTAINTY_M
            or abs(x) > 100 or abs(y) > 100):
        return None, "path_tracking_unknown"
    # Target a point ahead on the saved line, with a bounded approach angle.
    correction = max(-30, min(30, math.degrees(math.atan2(-x, LOOKAHEAD_M))))
    on_path = abs(x) + uncertainty <= RECOVERY_TOLERANCE_M
    bearing = (yaw + (0 if on_path else correction)) % 360
    return dict(reference_yaw=yaw, cross_track_m=x, along_track_m=y,
                uncertainty_m=uncertainty, target_bearing=bearing,
                on_path=on_path, aligned=abs(delta(yaw, sample["yaw_deg"])) <= 6), None


def gps_target(sample, camera, now, delta):
    """Validate GPS intent. Local range and image checks still authorize each cue."""
    goal = sample.get("gps_goal")
    if not isinstance(goal, dict):
        return None, "gps_tracking_unknown"
    at = goal.get("at_ms")
    bearing, reference, cross, accuracy, remaining, progress = (goal.get(k) for k in (
        "bearing", "reference_yaw", "cross_track_m", "accuracy_m", "remaining_m", "progress_m"))
    if (type(at) is not int or not -2000 <= now-at <= 12000
            or not all(map(number, (bearing, reference, cross, accuracy, remaining, progress)))
            or not 0 <= bearing < 360 or not 0 <= reference < 360 or not 0 <= accuracy <= 25
            or remaining < 0 or progress < 0 or type(goal.get("crossing")) is not bool):
        return None, "gps_tracking_unknown"
    if goal["crossing"] or camera.get("crossing") is True:
        return None, "crossing_requires_confirmation"
    if goal.get("turn_uncertain") is True:
        return None, "route_turn_location_uncertain"
    if sample.get("path_tracking") is True:
        route, problem = route_target(sample, now, delta)
        if route:
            route["source"] = "local_detour"
        return route, problem
    return dict(reference_yaw=reference, cross_track_m=cross, along_track_m=progress,
                uncertainty_m=accuracy, target_bearing=bearing, source="gps",
                on_path=abs(cross)<=accuracy+3, aligned=abs(delta(bearing, sample["yaw_deg"]))<=6), None
