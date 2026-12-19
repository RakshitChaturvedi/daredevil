"""Deterministic sensor pairs and simulated DetectLabels responses, without hardware."""

from time import perf_counter_ns
from engine import decide, heading
from vision import summarize

SCENES = {
    "hall": "Open hallway",
    "chair": "Chair on the left",
    "box": "Box on the right",
    "conflict": "Both paths blocked",
    "sweep": "Opening behind",
    "drift": "Off the route heading",
    "drift_blocked": "Route correction blocked",
    "drop": "Floor drops away",
    "step": "Raised threshold",
    "dark": "Dark camera",
    "lost": "Camera delayed",
}


def inputs(yaw, at, columns, floor_mm=1100, object_name=None, dark=False, lag=60):
    shared = dict(schema=2, session="sim")
    sample = dict(scan="simulation", at_ms=at, yaw_deg=yaw, aligned=True, baseline_mm=1100,
                  floor=dict(**shared, kind="vl53l0x", tick_ms=at, seq=at, raw_mm=floor_mm,
                             timeout=False),
                  front=dict(**shared, kind="vl53l5cx", tick_ms=at+8, seq=at+1,
                             order="serial_row_major", shape=[4, 4],
                             raw_mm=[x + extra for extra in (94, 36, 0, 22) for x in columns]))
    labels = [dict(Name="Indoors", Confidence=96, Instances=[])]
    if object_name:
        box = dict(Left=0.05, Top=0.28, Width=0.40, Height=0.61)
        labels.append(dict(Name=object_name, Confidence=94,
                           Instances=[dict(BoundingBox=box, Confidence=92)]))
    response = dict(Labels=labels, ImageProperties=dict(
        Quality=dict(Brightness=5 if dark else 62, Sharpness=87)))
    return sample, summarize(response, at-lag, yaw)


def replay(config):
    scene, yaw = config["scene"], config.get("yaw", 0)
    if scene not in SCENES or not heading(yaw):
        raise ValueError("Invalid scene or yaw")
    open_grid = [2180, 2520, 2640, 2260]
    columns = dict(box=[2310, 2270, 780, 720], conflict=[2200, 2100, 800, 850],
                   drift_blocked=[900, 890, 2640, 2260],
                   sweep=[900, 890, 870, 920]).get(scene, open_grid)
    floor = dict(drop=1430, step=880).get(scene, 1100)
    label = "Chair" if scene in ("chair", "conflict") else None
    now = 100000
    history = []
    if scene == "sweep":
        # Rotate a stationary fixture through six distinct fields of view.
        for i in range(1, 6):
            at = now - (6-i)*1000
            grid = [850, 2460, 2530, 900] if i == 4 else columns
            packet, photo = inputs((yaw + 60*i) % 360, at, grid)
            _, history = decide(packet, photo, history, at+12)
    trace = []
    for at in (now-350, now):
        packet, photo = inputs(yaw, at, columns, floor, label, scene == "dark",
                               1800 if scene == "lost" else 60)
        if scene in ("drift", "drift_blocked"):
            packet["route_yaw_deg"] = (yaw - 12) % 360
        start = perf_counter_ns()
        cue, history = decide(packet, photo, history, at+15)
        elapsed = perf_counter_ns()-start
        trace.append(cue["action"])
    return dict(simulated=True, scene=scene, yaw=yaw, grid=packet["front"]["raw_mm"],
                floor_mm=floor, baseline_mm=packet["baseline_mm"], camera=photo,
                camera_age_ms=now+15-photo["at_ms"], trace=trace, cue=cue,
                compute_us=round(elapsed/1000, 2))
