"""HTTP boundary for the stationary, observation-only Android bench page."""

import base64
import hashlib
import hmac
import json
import os
from pathlib import Path
import re

import service
from engine import heading, hold
from gps_route import request_route, RouteUnavailable

ASSETS = {"/": "phone.html", "/usb.js": "usb.js", "/sensor_ble.js": "sensor_ble.js", "/orientation.js": "orientation.js",
          "/voice_commands.js": "voice_commands.js", "/path_tracker.js": "path_tracker.js", "/gps_navigation.js": "gps_navigation.js", "/indoor_navigation.js": "indoor_navigation.js", "/phone.js": "phone.js"}
LIMIT = 450_000
HEADERS = {
    "cache-control": "no-store",
    "referrer-policy": "no-referrer",
    "x-content-type-options": "nosniff",
    "permissions-policy": "camera=(self), usb=(self), bluetooth=(self), microphone=(self), geolocation=(self)",
    "content-security-policy": "default-src 'self'; style-src 'unsafe-inline'; "
                               "frame-ancestors 'none'; object-src 'none'; base-uri 'none'",
}


def response(code, value, mime="application/json"):
    return {"statusCode": code, "headers": {**HEADERS, "content-type": mime + "; charset=utf-8"},
            "body": json.dumps(value, allow_nan=False) if mime == "application/json" else value}


def dispatch(method, path, headers, data, backend, token_hash):
    if method == "GET" and path in ASSETS:
        text = Path(__file__).with_name(ASSETS[path]).read_text(encoding="utf8")
        return response(200, text, "text/html" if path == "/" else "text/javascript")
    if method != "POST" or path not in ("/api/status", "/api/vision", "/api/guide", "/api/route"):
        return response(404, {})
    if headers.get("x-sarathi") != "bench" or not headers.get("content-type","").startswith("application/json"):
        return response(403, {})
    if token_hash is not None:
        token = headers.get("authorization", "")
        digest = hashlib.sha256(token.removeprefix("Bearer ").encode()).hexdigest()
        if not token.startswith("Bearer ") or not token_hash or not hmac.compare_digest(digest, token_hash):
            return response(401, {})
        expires = int(os.environ.get("PHONE_EXPIRES_AT", "0"))
        if expires and service.clock() >= expires * 1000:
            return response(401, {})
    if path == "/api/status":
        return response(200, {"backend": backend.name, "server_ms": service.clock()})
    if len(data) > LIMIT:
        return response(413, {})
    try:
        body = json.loads(data)
        if path == "/api/route":
            if not isinstance(body, dict):
                return response(400, {})
            try:
                return response(200, request_route(body, service.routing_client))
            except RouteUnavailable as exc:
                return response(422, {"error": str(exc)})
        if not isinstance(body, dict) or not re.fullmatch("[a-f0-9]{32}", str(body.get("scan", ""))):
            return response(400, {})
        # Never accept synthetic replay requests or steering inputs from the phone.
        common = dict(scan="phone_" + body["scan"], yaw_deg=body.get("yaw_deg", 0),
                      at_ms=body["at_ms"])
        if type(common["at_ms"]) is not int or not heading(common["yaw_deg"]):
            return response(400, {})
        if path == "/api/vision":
            image = body["image_b64"]
            if not isinstance(image, str) or not image:
                return response(400, {})
            return response(200, backend.photo(dict(**common, image_b64=image),
                                               body.get("reference") is True))
        front = body["front"]
        if not isinstance(front, dict) or not isinstance(front.get("raw_mm"), list):
            return response(400, hold("grid_unknown"))
        # Firmware sends raw serial order. Camera and guidance use the handle view.
        sample = dict(**common, aligned=body.get("aligned") is True,
                      arrival_only=body.get("timing") != "device",
                      corridor=body.get("mode") == "corridor",
                      orientation_available=body.get("orientation_available") is True,
                      path_tracking=body.get("path_tracking") is True,
                      path_pose=body.get("path_pose"),
                      gps_tracking=body.get("gps_tracking") is True,
                      gps_goal=body.get("gps_goal"),
                      indoor_tracking=body.get("indoor_tracking") is True,
                      indoor_distance_m=body.get("indoor_distance_m"),
                      manual_scan=True,
                      baseline_mm=body.get("baseline_mm"), floor=body.get("floor"),
                      front={**front, "raw_mm": front["raw_mm"][::-1]})
        result = backend.sensor(sample)
        # Plain text has no acquisition timestamps or boot identity. Never release
        # a direction based only on host arrival times.
        if sample["arrival_only"] and result["action"] != "HOLD":
            result = hold("arrival_only")
        return response(200, result)
    except (KeyError, ValueError, TypeError, RecursionError):
        return response(400, hold("malformed"))
    except Exception:
        return response(503, hold("unavailable"))


class Cloud:
    name = "AWS Rekognition"

    @staticmethod
    def photo(data, reference):
        if reference:
            return {"stored": False, "problem": "reference_local_only"}
        return service.vision(data, None)

    @staticmethod
    def sensor(data):
        return service.guide(data, None)


def gateway(event, allowed):
    path = event["rawPath"]
    if path not in allowed:
        return response(404, {})
    body = event.get("body") or ""
    if event.get("isBase64Encoded"):
        body = base64.b64decode(body)
    headers = {k.lower(): v for k, v in event.get("headers", {}).items()}
    return dispatch(event["requestContext"]["http"]["method"], path, headers, body,
                    Cloud, os.environ.get("PHONE_TOKEN_HASH", ""))


def guide_entry(event, context):
    if "requestContext" in event:
        return gateway(event, {*ASSETS, "/api/status", "/api/guide"})
    return service.guide(event, context)


def vision_entry(event, context):
    if "requestContext" in event:
        return gateway(event, {"/api/vision"})
    return service.vision(event, context)


def route_entry(event, context):
    return gateway(event, {"/api/route"})
