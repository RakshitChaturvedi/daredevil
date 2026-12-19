"""Local replay viewer. Optional signed invocation of an already deployed guide."""

import argparse
from functools import partial
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import statistics
import sys
import time
from urllib.parse import parse_qs, urlsplit

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "src"))
from scenarios import SCENES, inputs
from engine import decide
from service import guide


def benchmark():
    timings = []
    for scene in SCENES:
        out = guide({"replay": {"scene": scene}}, None)
        cue = out["cue"]
        print(f"{scene:10} {cue['action']:8} {str(cue['turn_deg']):5} {cue['reason']}")
    frames = [inputs(355, at, [900, 850, 2160, 2240]) for at in (10000, 10350)]
    _, prior = decide(*frames[0], [], 10010)
    for _ in range(10000):
        begin = time.perf_counter_ns()
        decide(*frames[1], prior, 10360)
        timings.append((time.perf_counter_ns() - begin) / 1000)
    print("Local decision only, 10,000 runs, microseconds")
    print(f"median {statistics.median(timings):.2f}   p95 {statistics.quantiles(timings, n=100)[94]:.2f}")


def invoke(client, function, event):
    response = client.invoke(FunctionName=function, InvocationType="RequestResponse",
                             Payload=json.dumps(event).encode())
    if "FunctionError" in response:
        raise RuntimeError("Lambda call failed")
    return json.load(response["Payload"])


class Viewer(BaseHTTPRequestHandler):
    def reply(self, status, data, mime="application/json"):
        self.send_response(status)
        self.send_header("Content-Type", mime + "; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Frame-Options", "DENY")
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        url = urlsplit(self.path)
        if url.path == "/":
            return self.reply(200, (ROOT / "index.html").read_bytes(), "text/html")
        if url.path != "/replay" or self.headers.get("X-Sarathi") != "replay":
            return self.reply(404, b"{}")
        try:
            params = parse_qs(url.query)
            scene, yaw = params["scene"][0], int(params["yaw"][0])
            if scene not in SCENES or not 0 <= yaw < 360:
                raise ValueError()
        except (KeyError, ValueError):
            return self.reply(400, b"{}")
        try:
            start = time.perf_counter()
            result = self.server.run({"replay": dict(scene=scene, yaw=yaw)})
            if result.get("simulated") is not True:
                raise RuntimeError()
            result.update(backend=self.server.backend, scenes=SCENES,
                          elapsed_ms=round((time.perf_counter()-start)*1000, 2))
            return self.reply(200, json.dumps(result).encode())
        except Exception:
            return self.reply(503, b'{"action":"HOLD"}')


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--function", help="Deployed GuideFunction name (uses AWS)")
    parser.add_argument("--benchmark", action="store_true")
    args = parser.parse_args()
    if args.benchmark:
        benchmark()
    else:
        with ThreadingHTTPServer(("127.0.0.1", args.port), Viewer) as server:
            if args.function:
                import boto3
                server.run = partial(invoke, boto3.client("lambda"), args.function)
                server.backend = "AWS Lambda"
            else:
                server.run = partial(guide, context=None)
                server.backend = "Local"
            print(f"{server.backend} replay at http://127.0.0.1:{server.server_port}/", flush=True)
            server.serve_forever()
