"""Indoor demo. A bearing points the simulated cane. Nothing here drives hardware."""

from vision import number
from path_recovery import route_target, gps_target
from indoor_route import indoor_target

# Synthetic calibration, in degrees, millimetres and milliseconds.
COLUMN = 15
OPEN = 1500
SENSOR_AGE = 550
CAMERA_AGE = 1200
SWEEP_AGE = 8000


def delta(target, facing):
    return (target - facing + 180) % 360 - 180


def mm(x):
    return type(x) is int and 1 <= x <= 4000


def heading(x):
    return number(x) and 0 <= x < 360


def hold(reason):
    return dict(action="HOLD", reason=reason, bearing_deg=None, turn_deg=None,
                expires_ms=0, lanes_mm=[None] * 3, observations=[])


def inspect(s, camera, now, *, allow_missing=False):
    """Check a synchronized sample. Raw records have the firmware's schema 2 layout."""
    at, yaw = s.get("at_ms"), s.get("yaw_deg")
    if type(at) is not int or not 0 <= now - at < SENSOR_AGE:
        return "stale_sensors"
    base = s.get("baseline_mm")
    if not heading(yaw) or s.get("aligned") is not True or not mm(base) or not 100 <= base <= 2000:
        return "uncalibrated"
    floor, front = s.get("floor"), s.get("front")
    for r, kind in ((floor, "vl53l0x"), (front, "vl53l5cx")):
        if (not isinstance(r, dict) or r.get("kind") != kind or r.get("schema") != 2
                or type(r.get("tick_ms")) is not int or r["tick_ms"] < 0
                or type(r.get("seq")) is not int or r["seq"] < 0):
            return "missing_data"
    if (not isinstance(front.get("session"), str) or not 1 <= len(front["session"]) <= 64
            or front["session"] != floor.get("session") or floor["seq"] >= front["seq"]
            or not 0 <= front["tick_ms"] - floor["tick_ms"] <= 150):
        return "unpaired"
    ground = floor.get("raw_mm")
    if floor.get("timeout") is not False or not mm(ground):
        return "floor_unknown"
    if abs(ground - base) >= 150:
        return "possible_drop" if ground > base else "possible_step"
    grid = front.get("raw_mm")
    if (front.get("shape") != [4, 4] or front.get("order") != "serial_row_major"
            or not isinstance(grid, list) or len(grid) != 16
            or not all(mm(value) or (allow_missing and value is None) for value in grid)):
        return "grid_unknown"
    if any(value is not None and value < 350 for value in grid):
        return "too_close"
    if not isinstance(camera, dict) or type(camera.get("at_ms")) is not int:
        return "vision_unknown"
    if not 0 <= now - camera["at_ms"] < CAMERA_AGE or camera["at_ms"] > at + 150:
        return "stale_vision"
    if not heading(camera.get("yaw_deg")) or abs(delta(camera["yaw_deg"], yaw)) > 4:
        return "camera_misaligned"
    mask = camera.get("blocked")
    if not isinstance(mask, list) or len(mask) != 4 or any(type(x) is not bool for x in mask):
        return "vision_unknown"
    # A host-timed USB packet must not contribute to later confirmations.
    return camera.get("problem", "vision_unknown") or ("arrival_only" if s.get("arrival_only") else None)


def decide(sample, camera, history, now):
    """Return a cue and bounded history for one stationary scan session."""
    if sample.get("corridor"):
        return observe_corridor(sample, camera, history, now)
    problem = inspect(sample, camera, now)
    if problem:
        cue = hold(problem)
        if sample.get("manual_scan"):
            cue["scan_turn_deg"] = manual_scan_turn(sample, camera, now)
            if cue["scan_turn_deg"] is not None:
                cue["scan_expires_ms"] = min(sample["at_ms"] + SENSOR_AGE, camera["at_ms"] + CAMERA_AGE)
                cue["camera_at_ms"] = camera["at_ms"]
        return cue, []
    at, yaw = sample["at_ms"], sample["yaw_deg"]
    grid = sample["front"]["raw_mm"]
    columns = [min(grid[i::4]) for i in range(4)]
    lanes = [None if any(camera["blocked"][i:i+2]) else min(columns[i:i+2])
             for i in range(3)]
    # Only the current view can authorize a simulated forward cue. Prior views
    # are useful for pointing during a stationary sweep, never for clearance.
    recent = [v for v in history if 0 < at - v["at"] and now - v["at"] < SWEEP_AGE]
    last = recent[-1] if recent else None
    view = dict(at=at, yaw=yaw, lanes=lanes, camera_at=camera["at_ms"], confirmed=False)
    # Discard superseded sightings, including ones where a new obstacle appeared.
    recent = [v for v in recent if abs(delta(v["yaw"], yaw)) >= 2 * COLUMN]
    recent.append(view)
    cues = hold("blocked")
    cues.update(lanes_mm=lanes, observations=recent)
    if sample.get("manual_scan"):
        cues["camera_at_ms"] = camera["at_ms"]
    expires = min(at + SENSOR_AGE, camera["at_ms"] + CAMERA_AGE)

    def point(angle, reason, action="POINT"):
        bearing = angle % 360
        cues.update(action=action, reason=reason, bearing_deg=bearing,
                    turn_deg=delta(bearing, yaw), expires_ms=expires)

    route = sample.get("route_yaw_deg")
    if heading(route) and abs(delta(route, yaw)) > 6:
        # Heading correction is limited to an opening backed by the current view.
        # A heading alone cannot indicate lateral position within a corridor.
        correction = delta(route, yaw)
        side = 0 if correction < 0 else 2
        if abs(correction) <= COLUMN and (lanes[side] or 0) >= OPEN:
            point(route, "route_correction")
        else:
            cues["reason"] = "route_needs_rescan"
        return cues, recent

    if (lanes[1] or 0) >= OPEN:
        # Confirm with distinct frames. Faster sensor updates may retain that
        # confirmation only while the same image and sensor stream remain valid.
        if (last and abs(delta(last["yaw"], yaw)) <= 4 and at - last["at"] <= SENSOR_AGE
                and (last["lanes"][1] or 0) >= OPEN
                and (camera["at_ms"] > last["camera_at"]
                     or (last.get("confirmed") and camera["at_ms"] == last["camera_at"]))):
            view["confirmed"] = True
            point(yaw, "ahead", "FORWARD")
        else:
            cues["reason"] = "confirming"
    else:
        options = []
        for v in recent:
            for offset, distance in zip((-COLUMN, 0, COLUMN), v["lanes"]):
                if distance is None or distance < OPEN:
                    continue
                angle = v["yaw"] + offset
                turn = abs(delta(angle, yaw))
                if v is not view and turn <= 2 * COLUMN:
                    continue
                # Prefer visible openings, then shorter turns and larger clearance.
                options.append((v is view, -turn, distance, v["at"], angle))
        if options:
            visible, _, _, _, angle = max(options)
            point(angle, "side_opening" if visible else "rescan")
    return cues, recent


def observe_corridor(sample, camera, history, now):
    """Identify currently observed openings. Keep all phone corridor runs on HOLD."""
    if sample.get("orientation_available") is not True:
        return hold("orientation_unknown"), []
    problem = inspect(sample, camera, now, allow_missing=True)
    if problem not in (None, "arrival_only"):
        cue = hold(problem)
        if problem in ("possible_drop", "possible_step", "floor_unknown", "too_close", "unlocated_hazard"):
            cue["corridor_context"] = {"cause": problem}
        return cue, []

    gps_tracking = sample.get("gps_tracking") is True
    indoor_tracking = sample.get("indoor_tracking") is True
    tracking = sample.get("path_tracking") is True or gps_tracking or indoor_tracking
    if indoor_tracking:
        route, tracking_problem = indoor_target(sample, camera, now, delta)
    elif gps_tracking:
        route, tracking_problem = gps_target(sample, camera, now, delta)
    else:
        route, tracking_problem = route_target(sample, now, delta) if tracking else (None, None)
    if tracking and (tracking_problem or problem == "arrival_only"):
        return hold(tracking_problem or "arrival_only"), []

    grid = sample["front"]["raw_mm"]
    columns = [min(grid[i::4]) if all(map(mm, grid[i::4])) else None for i in range(4)]
    blocked = camera["blocked"]
    lanes = [min(columns[i:i+2])
             if not any(blocked[i:i+2]) and all(map(mm, columns[i:i+2])) else None
             for i in range(3)]
    at, yaw = sample["at_ms"], sample["yaw_deg"]
    previous = history[-1] if history and history[-1].get("mode") == "corridor" else {}
    if indoor_tracking and route["near_destination"]:
        current = {"mode": "corridor", "arrival": True, "at": at, "camera_at": camera["at_ms"]}
        cue = hold("indoor_arrival_confirming")
        cue["path"] = {**route, "phase": "arrival_confirming"}
        if previous.get("arrival") and 0 < current["camera_at"]-previous["camera_at"] <= 2000:
            cue["reason"] = "indoor_arrived"
            cue["path"]["phase"] = "arrived"
        return cue, [current]
    if previous.get("arrival"):
        previous = {}
    heading_goal = previous.get("goal")
    if not heading(heading_goal) or at - previous.get("goal_at", 0) > SWEEP_AGE:
        heading_goal = yaw
        goal_at = at
    else:
        goal_at = previous["goal_at"]

    front_ranges = [value for i, value in enumerate(grid) if i % 4 in (1, 2) and mm(value)]
    nearest = min(front_ranges, default=None)
    ahead_has_obstacle = any(blocked[1:3]) or (nearest is not None and nearest < OPEN)
    choices = [i for i, distance in enumerate(lanes) if (distance or 0) >= OPEN]
    cue = hold("corridor_blocked" if ahead_has_obstacle else "corridor_depth_unknown")
    cue["lanes_mm"] = lanes
    cause = corridor_obstacle(camera) if any(blocked[1:3]) else "range_ahead"
    cue["corridor_context"] = {"cause": cause if ahead_has_obstacle else "depth_unknown",
                               "front_mm": nearest}
    if route:
        cue["path"] = {**route, "phase": "detour" if ahead_has_obstacle else "rejoining"}
        if route["on_path"] and route["aligned"] and not ahead_has_obstacle:
            cue["path"]["phase"] = "following"
    if not choices or (1 not in choices and not ahead_has_obstacle and not route):
        return cue, []

    bearings = [(yaw + (i-1)*COLUMN) % 360 for i in range(3)]
    if route:
        heading_goal = route["target_bearing"]
        desired = delta(heading_goal, yaw)
        index = (1 if 1 in choices and abs(desired) <= 10 else
                 min(choices, key=lambda i: (abs(delta(bearings[i], heading_goal)), abs(i-1), -lanes[i])))
        if not ahead_has_obstacle and abs(desired) > 10 and (index == 1 or abs(delta(bearings[index], heading_goal)) >= abs(desired)):
            # Continue beside an obstruction only with a clear current center
            # lane and a heading close to the original forward direction.
            if 1 in choices and abs(delta(route["reference_yaw"], yaw)) <= 10:
                index = 1
                heading_goal = yaw
                cue["path"]["phase"] = "passing_obstacle"
            else:
                cue["reason"] = "return_path_blocked"
                cue["path"]["phase"] = "blocked"
                return cue, []
    elif 1 in choices and abs(delta(heading_goal, yaw)) <= 10:
        index = 1
    else:
        index = min(choices, key=lambda i: (abs(delta(bearings[i], heading_goal)), abs(i-1), -lanes[i]))
    selected = bearings[index]
    # Make small corrections within the visible centre lane toward the saved heading.
    if index == 1 and abs(delta(heading_goal, yaw)) <= 10:
        selected = heading_goal
    turn = round(delta(selected, yaw))
    if abs(turn) < 5:
        turn = 0
    presented = {"mode": "corridor", "at": at, "camera_at": camera["at_ms"],
                 "yaw": yaw, "lane": index, "turn": turn, "confirmed": False,
                 "goal": heading_goal, "goal_at": goal_at}
    consistent = (
        previous.get("lane") == index
        and abs(delta(yaw, previous["yaw"])) <= 4
        and abs(turn - previous["turn"]) <= 3
        and 0 < at - previous["at"] <= 1500
        and camera["at_ms"] >= previous["camera_at"]
    )
    if not consistent or (camera["at_ms"] == previous["camera_at"] and not previous["confirmed"]):
        cue["reason"] = "corridor_confirming"
        return cue, [presented]
    presented["confirmed"] = True
    if index == 1 and turn == 0:
        presented["goal_at"] = at
    cue.update(reason="ahead_observed" if turn == 0 else "side_observed",
               corridor={"turn_deg": turn, "bearing_deg": selected,
                         "expires_ms": min(at + SENSOR_AGE, camera["at_ms"] + CAMERA_AGE)},
               camera_at_ms=camera["at_ms"])
    if turn:
        # Physical polarity measured on the bench. This is a preview, never a
        # timed motor command. Turning the steering wheel and turning the cane
        # are different measurements.
        cue["corridor"]["motor_preview"] = "FWD" if turn < 0 else "REV"
    if not ahead_has_obstacle:
        if route and cue["path"]["phase"] in ("rejoining", "passing_obstacle"):
            cue["corridor_context"]["cause"] = ("path_recovery" if cue["path"]["phase"] == "rejoining" else "passing_obstacle")
        else:
            cue["corridor_context"]["cause"] = "heading_correction" if turn else "opening_ahead"
    return cue, [presented]


def corridor_obstacle(camera):
    # Rekognition can assign several overlapping labels to one subject.
    # Report presence in the central view without estimating people counts.
    names = {item["name"].casefold() for item in camera.get("objects", [])
             if item["left"] < .75 and item["right"] > .25}
    if names & {"person", "human", "man", "woman", "adult", "child", "boy", "girl"}:
        return "person_ahead"
    if "chair" in names:
        return "chair_ahead"
    if names & {"table", "desk"}:
        return "table_ahead"
    return "object_ahead"


def manual_scan_turn(sample, camera, now):
    """Suggest where to look next during a stationary bench test."""
    if not camera or camera.get("problem") not in (None, "unlocated_hazard"):
        return None
    at, captured = sample.get("at_ms"), camera.get("at_ms")
    if (type(at) is not int or not 0 <= now-at < SENSOR_AGE
            or type(captured) is not int or not 0 <= now-captured < CAMERA_AGE
            or captured > at+150 or sample.get("aligned") is not True):
        return None
    yaw, image_yaw = sample.get("yaw_deg"), camera.get("yaw_deg")
    if not heading(yaw) or not heading(image_yaw) or abs(delta(yaw, image_yaw)) > 4:
        return None
    floor, front = sample.get("floor"), sample.get("front")
    if not isinstance(floor, dict) or not isinstance(front, dict):
        return None
    ft, gt = floor.get("tick_ms"), front.get("tick_ms")
    if (type(ft) is not int or type(gt) is not int or not 0 <= gt-ft <= 150
            or not floor.get("session") or floor["session"] != front.get("session")):
        return None
    base, distance = sample.get("baseline_mm"), floor.get("raw_mm")
    if (not mm(base) or not 100 <= base <= 2000 or not mm(distance)
            or floor.get("timeout") is not False or abs(distance-base) >= 150):
        return None
    grid, blocked = front.get("raw_mm"), camera.get("blocked")
    if not isinstance(grid, list) or len(grid) != 16 or not isinstance(blocked, list) or len(blocked) != 4:
        return None
    valid = [value for value in grid if mm(value)]
    if not valid or min(valid) < 350:
        return None
    columns = [min((v for v in grid[i::4] if mm(v)), default=0) for i in range(4)]
    near = [0 < distance < 1300 for distance in columns]
    if camera.get("problem") == "unlocated_hazard" and not any(blocked):
        # The image flags an obstacle but cannot place it. For an in-place
        # scan only, use the range grid to choose which side to inspect.
        blocked = near
    if not any(camera_block and depth_near for camera_block, depth_near in zip(blocked, near)):
        return None
    # Prefer fewer nearby depth returns, then fewer image obstructions.
    left = (sum(near[:2]), sum(blocked[:2]))
    right = (sum(near[2:]), sum(blocked[2:]))
    if left != right:
        return -COLUMN if left < right else COLUMN
    # Avoid picking a direction from an exact tie or a small range fluctuation.
    if columns[0] and columns[3] and abs(columns[0]-columns[3]) >= 200:
        return -COLUMN if columns[0] > columns[3] else COLUMN
    return None
