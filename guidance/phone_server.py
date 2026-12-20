"""Loopback-only Android bench server. No AWS calls, no motor output, no photo files."""

import argparse
import asyncio
import base64
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from io import BytesIO
import math
from pathlib import Path
import sys
import threading

from PIL import Image, ImageChops, ImageDraw, ImageStat, UnidentifiedImageError

sys.path.insert(0, str(Path(__file__).resolve().parent / "src"))
from engine import CAMERA_AGE, decide, decision_trace, hold
from phone_api import LIMIT, dispatch
from service import clock


def compare(raw, reference, learn=False):
    """Detect changes to a fixed scene. Keep only a small, volatile reference."""
    with Image.open(BytesIO(raw), formats=["JPEG"]) as source:
        if not (128 <= source.width <= 1280 and 96 <= source.height <= 960):
            raise ValueError("Bad camera size")
        image = source.convert("RGB").resize((96, 72), Image.Resampling.BOX)
    light = ImageStat.Stat(image.convert("L")).mean[0]
    result = {"blocked": [False] * 4, "objects": [], "tiles": [], "problem": None}
    if not 18 < light < 242:
        result["problem"] = "poor_image"
        return result, None if learn else reference
    if learn:
        result["problem"] = "reference_saved"
        return result, image
    if reference is None:
        result["problem"] = "need_reference"
        return result, None

    # 4x4 visual change regions. Absolute colour change in a stationary,
    # aligned scene is evidence to block a column, never to clear one.
    diff = ImageChops.difference(image, reference)
    change = ImageChops.lighter(ImageChops.lighter(*diff.split()[:2]), diff.getchannel("B"))
    for row in range(4):
        for col in range(4):
            tile = change.crop((24*col, 18*row, 24*(col+1), 18*(row+1)))
            fraction = sum(tile.histogram()[38:]) / (24*18)
            if fraction >= 0.12:
                result["tiles"].append(row*4+col)
                result["blocked"][col] = True
    if len(result["tiles"]) >= 12:
        result["problem"] = "scene_changed"
        return result, None
    return result, reference


class Bench:
    name = "Local comparison"

    def __init__(self, *, model_review=False, maps=False):
        self.lock = threading.Lock()
        self.scans = {}
        self.model_review = model_review
        self.maps = maps

    def map_rehearsal(self, body):
        from navigation import NavigationRequest, RoutingError, WalkingProvider, _xy
        from rehearsal import campus

        async def calculate():
            request = NavigationRequest(action="start", **{
                key: body.get(key) for key in ("destination", "lat", "lng", "accuracy", "timestamp")
            })
            origin = request.fix()
            destination = (request.destination or "").strip()
            if not origin or not destination:
                return {"status": "A recent, precise GPS fix and a destination are required."}
            provider = WalkingProvider()
            try:
                places = await provider.search(destination, origin)
                if not places:
                    return {"status": "No matching destination. Include the campus and city."}
                if len(places) != 1:
                    return {"status": "Several places matched. Enter the full campus destination.",
                            "choices": [place.label for place in places]}
                route = await provider.route(origin, places[0])
            except RoutingError as exc:
                return {"status": str(exc)}
            bearings = []
            for a, b in zip(route.geometry, route.geometry[1:]):
                east, north = _xy(a, b)
                if math.hypot(east, north) >= 3:
                    bearings.append(math.degrees(math.atan2(east, north)) % 360)
            if not bearings:
                return {"status": "The map returned no usable walking segment."}
            first = bearings[0]
            next_turn = next((angle for angle in bearings[1:]
                              if abs((angle - first + 180) % 360 - 180) >= 20), first)
            result = campus(first, body.get("side", "right"), next_turn)
            result["map"] = {"destination": places[0].label, "distance_m": round(route.offsets[-1]),
                             "first_instruction": route.steps[0].instruction,
                             "segment_count": len(route.geometry)-1}
            return result

        return asyncio.run(calculate())

    def review_rehearsal(self, side):
        from model_review import VoiceVisionBrain, review
        from rehearsal import confirmed

        if side not in ("left", "right"):
            raise ValueError("Unknown scene")
        right = side == "right"
        ranges = [780, 820, 2200, 2300]
        box = (.05, .45) if right else (.55, .95)
        step = confirmed(359, 359, ranges if right else ranges[::-1], box=box, with_trace=True)
        image = Image.new("RGB", (512, 384), "#a5b6bd")
        draw = ImageDraw.Draw(image)
        draw.rectangle((0, 145, 511, 383), fill="#778965")
        draw.polygon(((190, 145), (322, 145), (511, 383), (0, 383)), fill="#bfc1be")
        left, edge = (int(x * 512) for x in box)
        draw.rounded_rectangle((left, 110, edge, 264), radius=12, fill="#644329")
        draw.rectangle((left+5, 251, left+22, 340), fill="#533820")
        draw.rectangle((edge-22, 251, edge-5, 340), fill="#533820")
        jpeg = BytesIO()
        image.save(jpeg, format="JPEG", quality=85)
        return asyncio.run(review(VoiceVisionBrain(), jpeg.getvalue(), step["trace"]))

    def state(self, scan):
        now = clock()
        self.scans = {k: v for k, v in self.scans.items() if now-v["seen"] < 120000}
        if scan not in self.scans and len(self.scans) >= 8:
            self.scans.pop(min(self.scans, key=lambda k: self.scans[k]["seen"]))
        state = self.scans.setdefault(scan, {})
        state["seen"] = now
        return state

    def photo(self, event, reference):
        at = event["at_ms"]
        with self.lock:
            state = self.state(event["scan"])
            if at <= state.get("photo_at", -1) or not 0 <= clock()-at < CAMERA_AGE:
                return {"stored": False, "problem": "stale_vision"}
            state["photo_at"] = at
            state["camera"] = None
            try:
                data = base64.b64decode(event["image_b64"], validate=True)
                frame, state["ref"] = compare(data, state.get("ref"), reference)
            except (OSError, ValueError, UnidentifiedImageError, Image.DecompressionBombError):
                state["history"] = []
                state["ref"] = None
                return {"stored": False, "problem": "invalid_image"}
            if frame["problem"]:
                state["history"] = []
            frame.update(at_ms=at, yaw_deg=event["yaw_deg"])
            state["camera"] = frame
            return {"stored": True, **frame, "age_ms": clock()-at}

    def sensor(self, sample):
        with self.lock:
            state = self.state(sample["scan"])
            at = sample["at_ms"]
            if at <= state.get("at", -1) or at > clock():
                return hold("out_of_order")
            state["at"] = at
            camera, prior, decided_at = state.get("camera"), state.get("history", []), clock()
            cue, history = decide(sample, camera, prior, decided_at)
            if history and (not sample.get("corridor") or "corridor_evidence" in cue):
                old = state.get("last")
                f, g = sample["floor"], sample["front"]
                if old and (g["session"] != old[0] or f["seq"] <= old[1] or f["tick_ms"] <= old[2]):
                    state["history"] = []
                    return hold("out_of_order")
                state["last"] = (g["session"], g["seq"], g["tick_ms"])
            state["history"] = history
            if sample.get("trace") is True:
                cue["trace"] = decision_trace(sample, camera, prior, decided_at)
            return cue


class Handler(BaseHTTPRequestHandler):
    def serve(self):
        port = self.server.server_port
        if self.headers.get("Host") not in (f"127.0.0.1:{port}", f"localhost:{port}"):
            return self.send_error(403)
        if self.command == "POST" and self.headers.get("Origin") != "http://" + self.headers["Host"]:
            return self.send_error(403)
        try:
            length = int(self.headers.get("Content-Length", 0))
        except ValueError:
            return self.send_error(400)
        if not 0 <= length <= LIMIT:
            return self.send_error(413)
        headers = {k.lower(): v for k, v in self.headers.items()}
        r = dispatch(self.command, self.path, headers, self.rfile.read(length), self.server.bench, None)
        content = r["body"].encode()
        self.send_response(r["statusCode"])
        for k, v in r["headers"].items():
            self.send_header(k, v)
        self.send_header("content-length", str(len(content)))
        self.end_headers()
        self.wfile.write(content)

    do_GET = do_POST = serve

    def log_message(self, *args):
        pass


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8790)
    parser.add_argument("--model-review", action="store_true",
                        help="allow an explicit, billable rehearsal vision review")
    parser.add_argument("--maps", action="store_true",
                        help="allow an explicit, billable Amazon Location route preview")
    args = parser.parse_args()
    with ThreadingHTTPServer(("127.0.0.1", args.port), Handler) as server:
        if args.maps:
            sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "voice_agent"))
        server.bench = Bench(model_review=args.model_review, maps=args.maps)
        print(f"Sarathi phone bench http://127.0.0.1:{server.server_port}/", flush=True)
        server.serve_forever()
