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
