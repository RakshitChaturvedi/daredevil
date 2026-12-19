"""Convert a phone image's Rekognition results into conservative column vetoes."""

import math


def number(x):
    return type(x) in (int, float) and abs(x) < 1e15 and math.isfinite(x)


def percent(x):
    return number(x) and 0 <= x <= 100


def summarize(response, at_ms, yaw_deg):
    """Camera crop and depth columns must share a calibrated horizontal view."""
    frame = dict(at_ms=at_ms, yaw_deg=yaw_deg, objects=[], blocked=[False] * 4,
                 problem="vision_unknown")
    if not isinstance(response, dict):
        return frame
    props = response.get("ImageProperties")
    quality = props.get("Quality") if isinstance(props, dict) else None
    labels = response.get("Labels")
    if not isinstance(quality, dict) or not isinstance(labels, list) or not labels:
        return frame
    light, sharp = quality.get("Brightness"), quality.get("Sharpness")
    if not (percent(light) and percent(sharp) and 12 <= light <= 95 and sharp >= 25):
        frame["problem"] = "poor_image"
        return frame

    # Scene labels alone cannot localize obstacles. Boxes veto columns but
    # never supply distance or assert that a corridor is walkable.
    unlocated = {"person", "chair", "table", "sofa", "stairs", "staircase",
                 "ladder", "box", "bicycle", "bench", "cart", "dog"}
    confident = False
    for label in labels:
        if not isinstance(label, dict) or not percent(label.get("Confidence")):
            return frame
        name, instances = label.get("Name"), label.get("Instances", [])
        if not isinstance(name, str) or not name or not isinstance(instances, list):
            return frame
        confident |= label["Confidence"] >= 70
        if label["Confidence"] >= 70 and name.casefold() in {"crosswalk", "zebra crossing", "traffic light", "traffic signal", "pedestrian crossing"}:
            frame["crossing"] = True
        if not instances and name.lower() in unlocated:
            frame["problem"] = "unlocated_hazard"
            return frame
        for item in instances:
            if not isinstance(item, dict) or not percent(item.get("Confidence")):
                return frame
            box = item.get("BoundingBox")
            if not isinstance(box, dict):
                return frame
            x, y, w, h = (box.get(k) for k in ("Left", "Top", "Width", "Height"))
            if not all(map(number, (x, y, w, h))) or w <= 0 or h <= 0:
                return frame
            left, right = max(0, x), min(1, x + w)
            if left >= right or y >= 1 or y + h <= 0:
                return frame
            frame["objects"].append(dict(name=name, left=left, right=right,
                                         top=max(0, y), bottom=min(1, y+h)))
            for i in range(4):
                if left < (i + 1) / 4 and right > i / 4:
                    frame["blocked"][i] = True
    if confident:
        frame["problem"] = None
    return frame
