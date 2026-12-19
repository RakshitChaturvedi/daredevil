"""Two private Lambda entry points. The sensor path never waits on image inference."""

import base64
from functools import lru_cache
import json
import os
import re
import time

from engine import decide, heading, hold, CAMERA_AGE
from vision import summarize


def clock():
    return time.time_ns() // 1_000_000


@lru_cache
def client(service):
    import boto3
    from botocore.config import Config
    return boto3.client(service, config=Config(connect_timeout=1, read_timeout=3,
                                               retries={"total_max_attempts": 1}))


@lru_cache(maxsize=2)
def routing_client(service):
    import boto3
    from botocore.config import Config
    return boto3.client(service, config=Config(connect_timeout=3, read_timeout=9,
                                               retries={"total_max_attempts": 1}))


def key(event):
    session = event.get("scan")
    if not isinstance(session, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", session):
        raise ValueError("Missing scan identifier")
    return dict(TableName=os.environ["STATE_TABLE"], Key={"scan": {"S": session}})


def num(value):
    return {"N": str(value)}


def vision(event, context):
    """Accept upright JPEG/PNG frames only. Persist the summary, never the image."""
    try:
        location = key(event)
        at, yaw = event["at_ms"], event["yaw_deg"]
        if type(at) is not int or not 0 <= clock() - at < CAMERA_AGE or not heading(yaw):
            return {"stored": False}
        result = None
        try:
            raw = base64.b64decode(event["image_b64"], validate=True)
            if 0 < len(raw) <= 2_000_000:
                result = client("rekognition").detect_labels(
                    Image={"Bytes": raw}, Features=["GENERAL_LABELS", "IMAGE_PROPERTIES"],
                    MinConfidence=50, MaxLabels=80)
        except Exception:
            # Replace a previous good image with unknown if the new analysis failed.
            result = None
        frame = summarize(result, at, yaw)
        client("dynamodb").update_item(
            **location, UpdateExpression="SET camera=:v, cameraAt=:t, expires=:e",
            ConditionExpression="attribute_not_exists(cameraAt) OR cameraAt < :t",
            ExpressionAttributeValues={":v": {"S": json.dumps(frame)}, ":t": num(at),
                                       ":e": num(clock() // 1000 + 120)})
        return {"stored": True, **frame, "age_ms": clock() - at}
    except Exception:
        return {"stored": False}


def guide(event, context):
    """The current sensor packet, prior scan and camera summary must agree."""
    try:
        if "replay" in event:
            from scenarios import replay
            return replay(event["replay"])
        location = key(event)
        table = client("dynamodb")
        old = table.get_item(**location, ConsistentRead=True).get("Item", {})
        camera = json.loads(old["camera"]["S"]) if "camera" in old else None
        state = json.loads(old["sweep"]["S"]) if "sweep" in old else {}
        at = event["at_ms"]
        if type(at) is not int or at > clock() or at <= state.get("at", -1):
            return hold("out_of_order")
        result, history = decide(event, camera, state.get("history", []), clock())
        state_new = dict(at=at, history=history)
        if history:
            front, floor = event["front"], event["floor"]
            if ("boot" in state and (state["boot"] != front["session"]
                    or floor["seq"] <= state["seq"] or floor["tick_ms"] <= state["tick"])):
                return hold("out_of_order")
            state_new.update(boot=front["session"], seq=front["seq"], tick=front["tick_ms"])
        else:
            for k in ("boot", "seq", "tick"):
                if k in state:
                    state_new[k] = state[k]
        # A newer photo or competing sensor call must invalidate this computation.
        expected = []
        values = {":h": {"S": json.dumps(state_new)}, ":at": num(at),
                  ":e": num(clock() // 1000 + 120)}
        for field in ("sampleAt", "cameraAt"):
            if field in old:
                values[":" + field] = old[field]
                expected.append(field + " = :" + field)
            else:
                expected.append("attribute_not_exists(" + field + ")")
        table.update_item(**location, UpdateExpression="SET sweep=:h, sampleAt=:at, expires=:e",
                          ConditionExpression=" AND ".join(expected),
                          ExpressionAttributeValues=values)
        if result["action"] != "HOLD" and clock() >= result["expires_ms"]:
            return hold("expired")
        if result.get("corridor") and clock() >= result["corridor"]["expires_ms"]:
            return hold("expired")
        return result
    except Exception:
        return hold("unavailable")
