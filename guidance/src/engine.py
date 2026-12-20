"""Indoor demo. A bearing points the simulated cane. Nothing here drives hardware."""

from vision import number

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


def decision_trace(sample, camera, history, now):
    return {"sample": {key: sample[key] for key in (
                "at_ms", "yaw_deg", "baseline_mm", "aligned", "arrival_only",
                "corridor", "orientation_available", "intended_heading_deg", "manual_scan", "floor", "front")
                if key in sample},
            "camera": camera, "history": history, "now_ms": now}


def corridor_columns(grid, camera):
    """Fuse aligned horizontal regions with forward range in the handle view."""
    ranges = [grid[i::4] for i in range(4)]
    nearest = [min((value for value in col if mm(value)), default=None) for col in ranges]
    states = ["blocked" if distance is not None and distance < OPEN
              else "open" if all(map(mm, col)) else "uncertain"
              for col, distance in zip(ranges, nearest)]
    regions = list(camera.get("objects", []))
    regions.extend({"name": "", "left": (cell % 4) / 4, "right": (cell % 4 + 1) / 4}
                   for cell in camera.get("tiles", []))
    contacts = [set() for _ in range(4)]
    uncertain = set()
    for region in regions:
        if not isinstance(region, dict):
            continue
        left, right, name = (region.get(key) for key in ("left", "right", "name"))
        if not (number(left) and number(right) and 0 <= left < right <= 1 and isinstance(name, str)):
            continue
        overlap = [min(right, (i+1)/4) - max(left, i/4) for i in range(4)]
        near = [i for i in range(4) if overlap[i] > 0 and states[i] == "blocked"]
        for i in near:
            contacts[i].add(name.casefold())
        # A near return can belong to this region based on horizontal alignment.
        # Substantial overlap into the next column makes that edge ambiguous:
        # its long returns may be background behind the object.
        uncertain.update(i for i in range(4) if states[i] == "open"
                         and overlap[i] >= .125 and any(abs(i-j) == 1 for j in near))
    for i in uncertain:
        states[i] = "uncertain"
    return nearest, states, contacts


def observe_corridor(sample, camera, history, now):
    """Classify the intended path and report confirmed stationary observations."""
    at, yaw = sample.get("at_ms"), sample.get("yaw_deg")
    front = sample.get("front")
    session = front.get("session") if isinstance(front, dict) else None
    previous = history[-1] if history and history[-1].get("mode") == "corridor" else {}
    if previous.get("session") != session:
        previous = {}
    goal = previous.get("goal")
    intent = sample.get("intended_heading_deg")
    if heading(intent) and intent != goal:
        goal = intent
        previous = {}
    track = {"mode": "corridor", "session": session, "goal": goal}

    problem = ("orientation_unknown" if sample.get("orientation_available") is not True
               else inspect(sample, camera, now, allow_missing=True))
    if problem not in (None, "arrival_only"):
        cue = hold(problem)
        cue["path_state"] = "blocked" if problem in ("possible_drop", "possible_step", "too_close") else "uncertain"
        cue["corridor_context"] = {"cause": problem}
        return cue, [track] if heading(goal) else []

    if not heading(goal):
        goal = yaw
        track["goal"] = goal
    correction = delta(goal, yaw)
    nearest, columns, contacts = corridor_columns(front["raw_mm"], camera)
    lane_states = ["blocked" if "blocked" in columns[i:i+2]
                   else "open" if columns[i:i+2] == ["open", "open"] else "uncertain"
                   for i in range(3)]
    lanes = [min(nearest[i:i+2]) if lane_states[i] == "open" else None for i in range(3)]
    intended = None
    if abs(correction) <= 22.5:
        intended = 1 if abs(correction) <= 10 else (0 if correction < 0 else 2)
    state = lane_states[intended] if intended is not None else "uncertain"
    bearings = [(yaw + (i-1)*COLUMN) % 360 for i in range(3)]
    sides = [i for i in (0, 2) if i != intended and lane_states[i] == "open"]
    index = intended if state == "open" else None
    if state == "blocked" and sides:
        # A lane must be open before heading or distance can favor it.
        index = min(sides, key=lambda i: (abs(delta(bearings[i], goal)), -lanes[i]))
    observed = "blocked_with_side" if state == "blocked" and index is not None else state

    relevant = slice(intended, intended+2) if intended is not None else slice(1, 3)
    nearest_path = min((d for d in nearest[relevant] if d is not None), default=None)
    names = set().union(*contacts[relevant])
    cause = (corridor_obstacle(names) if names else "range_ahead") if state == "blocked" else "depth_unknown"
    reason = ("route_needs_rescan" if intended is None else "corridor_blocked"
              if state == "blocked" else "corridor_depth_unknown")
    cue = hold(reason)
    cue.update(path_state=observed, lanes_mm=lanes,
               corridor_context={"cause": cause, "front_mm": nearest_path},
               corridor_evidence={"intended_bearing_deg": goal, "intended_lane": intended,
                                  "selected_lane": index,
                                  "columns_mm": nearest, "column_states": columns,
                                  "lane_states": lane_states,
                                  "near_camera_labels": [sorted(names - {""}) for names in contacts]})
    expires = min(at + SENSOR_AGE, camera["at_ms"] + CAMERA_AGE)
    if index is None:
        # A clear edge can justify looking again in place. It cannot establish
        # a two-column passage or release a fixture turn.
        if state == "blocked" and intended == 1:
            edges = [i for i in (0, 3) if columns[i] == "open"]
            if len(edges) == 1:
                cue.update(scan_turn_deg=-COLUMN if edges[0] == 0 else COLUMN,
                           scan_expires_ms=expires, camera_at_ms=camera["at_ms"])
        return cue, [track]

    selected = goal if index == intended else bearings[index]
    turn = round(delta(selected, yaw))
    if abs(turn) < 5:
        turn = 0
    presented = dict(track, at=at, camera_at=camera["at_ms"], yaw=yaw, lane=index,
                     turn=turn, path_state=observed, confirmed=False)
    consistent = (
        previous.get("lane") == index and previous.get("path_state") == observed
        and abs(delta(yaw, previous["yaw"])) <= 4
        and abs(turn - previous["turn"]) <= 3
        and 0 < at - previous["at"] <= 1500
        and camera["at_ms"] >= previous["camera_at"]
    )
    if not consistent or (camera["at_ms"] == previous["camera_at"] and not previous["confirmed"]):
        cue["reason"] = "corridor_confirming"
        if state == "open":
            cue["corridor_context"]["cause"] = "confirming"
        return cue, [presented]

    presented["confirmed"] = True
    cue.update(reason="ahead_observed" if turn == 0 else "side_observed",
               corridor={"turn_deg": turn, "bearing_deg": selected, "expires_ms": expires},
               camera_at_ms=camera["at_ms"])
    if turn:
        # Physical polarity measured on the bench. This is a preview.
        cue["corridor"]["motor_preview"] = "FWD" if turn < 0 else "REV"
    if state == "open":
        cue["corridor_context"]["cause"] = "heading_correction" if turn else "opening_ahead"
    return cue, [presented]


def corridor_obstacle(names):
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
