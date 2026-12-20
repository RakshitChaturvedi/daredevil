"""Replay the exact decision inputs exported by the phone page."""

import argparse
import json
from pathlib import Path
import sys


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("trace", type=Path)
    parser.add_argument("--engine-dir", type=Path, default=Path(__file__).with_name("src"),
                        help="directory containing engine.py and vision.py")
    args = parser.parse_args()
    sys.path.insert(0, str(args.engine_dir.resolve()))
    from engine import decide

    trace = json.loads(args.trace.read_text(encoding="utf-8"))
    if trace.get("schema") != 1 or not trace.get("frames"):
        parser.error("Expected a phone decision trace with at least one frame")
    for i, frame in enumerate(trace["frames"], 1):
        previous = frame["cue"]
        cue, _ = decide(frame["sample"], frame["camera"], frame["history"], frame["now_ms"])
        print(json.dumps({
            "frame": i,
            "recorded_reason": previous["reason"],
            "replayed_reason": cue["reason"],
            "recorded_turn_deg": turn(previous),
            "replayed_turn_deg": turn(cue),
            "path_state": cue.get("path_state"),
            "evidence": cue.get("corridor_evidence"),
        }))


def turn(cue):
    return cue.get("corridor", {}).get("turn_deg", cue.get("scan_turn_deg", cue.get("turn_deg")))


if __name__ == "__main__":
    main()
