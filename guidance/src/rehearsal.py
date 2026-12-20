"""Synthetic campus route exercised through the production corridor engine."""

from engine import decide, delta, heading
from scenarios import inputs


def observe(at, yaw, goal, columns, *, floor=1100, box=None):
    sample, camera = inputs(yaw, at, columns, floor)
    if box:
        camera["objects"] = [dict(name="Chair", left=box[0], right=box[1],
                                  top=.28, bottom=.89)]
    sample.update(corridor=True, orientation_available=True, intended_heading_deg=goal)
    return sample, camera


def confirmed(yaw, goal, columns, *, with_trace=False, **options):
    history = []
    for at in (10000, 10400):
        sample, camera = observe(at, yaw, goal, columns, **options)
        prior = history
        cue, history = decide(sample, camera, prior, at + 10)
    evidence = cue.get("corridor_evidence", {})
    step = dict(yaw_deg=yaw, goal_deg=goal, grid_mm=sample["front"]["raw_mm"],
                floor_mm=sample["floor"]["raw_mm"], baseline_mm=sample["baseline_mm"],
                camera=camera["objects"], cue=cue,
                valid_lanes=[i for i, state in enumerate(evidence.get("lane_states", []))
                             if state == "open"])
    if with_trace:
        step["trace"] = dict(sample=sample, camera=camera, history=prior, now_ms=at+10)
    return step


def campus(bearing=359, side="right", next_bearing=None):
    if (not heading(bearing) or side not in ("left", "right")
            or next_bearing is not None and not heading(next_bearing)):
        raise ValueError("Invalid route bearing or obstruction setting")
    sign = 1 if side == "right" else -1
    clear = [2300] * 4
    blocked = [800] * 4
    obstruction = [780, 820, 2200, 2300]
    columns = obstruction if sign > 0 else obstruction[::-1]
    box = (.05, .45) if sign > 0 else (.55, .95)
    detour = (bearing + sign * 15) % 360
    next_leg = (bearing - sign * 90) % 360 if next_bearing is None else next_bearing
    # Each sampled heading is evaluated against its own current view. The
    # simulated map bearing ranks openings without authorizing one by itself.
    scan = []
    for offset in range(0, 360, 30):
        yaw = (bearing + offset) % 360
        ranges = clear if offset == 0 else [2500] * 4 if offset == 180 else blocked
        view = confirmed(yaw, yaw, ranges)
        scan.append(dict(bearing_deg=yaw, state=view["cue"]["path_state"],
                         route_error_deg=abs(delta(bearing, yaw))))
    openings = [view for view in scan if view["state"] == "open"]
    opening = min(openings, key=lambda view: view["route_error_deg"])
    steps = [
        dict(name="Start of sidewalk", **confirmed(opening["bearing_deg"], bearing, clear)),
        dict(name="Obstacle on sidewalk", **confirmed(bearing, bearing, columns, box=box)),
        dict(name="Past the obstacle", **confirmed(detour, detour, clear)),
        dict(name="Change in floor height", **confirmed(detour, detour, clear, floor=1450)),
        dict(name="Path reacquired after a stationary check", **confirmed(detour, detour, clear)),
        dict(name="Map turn toward the destination", **confirmed(next_leg, next_leg, clear)),
    ]
    return dict(simulated=True, scan=scan, opening=opening, steps=steps,
                route_bearings_deg=[bearing, next_leg])
