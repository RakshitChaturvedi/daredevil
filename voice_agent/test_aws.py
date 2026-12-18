"""Part 2 AWS test suite: offline unit tests + opt-in live AWS smoke tests.

Run offline unit tests only ($0):
  pytest -v voice_agent/test_part2_aws.py

Run BOTH offline + live AWS checks (Bedrock, Polly, Transcribe):
  RUN_LIVE_AWS=1 pytest -v voice_agent/test_part2_aws.py
"""

from __future__ import annotations

import asyncio
import base64
import copy
import io
import json
import os
import struct
import sys
import zlib
from pathlib import Path
from typing import Any

import pytest
from dotenv import load_dotenv
from fastapi.testclient import TestClient

VOICE_DIR = Path(__file__).resolve().parent
load_dotenv(VOICE_DIR / ".env")
if str(VOICE_DIR) not in sys.path:
    sys.path.insert(0, str(VOICE_DIR))

import brain  # noqa: E402
import server  # noqa: E402
import speech  # noqa: E402

INITIAL_STATE = copy.deepcopy(server.APP_STATE)
RUN_LIVE_AWS = os.environ.get("RUN_LIVE_AWS", "").strip().lower() in {"1", "true", "yes"}


def _make_solid_png_data_url(width: int = 64, height: int = 64, rgb: tuple[int, int, int] = (220, 30, 30)) -> str:
    """Build a valid RGB PNG data URL using Python stdlib only (no Pillow needed)."""
    def chunk(ctype: bytes, data: bytes) -> bytes:
        crc = zlib.crc32(ctype + data) & 0xFFFFFFFF
        return struct.pack("!I", len(data)) + ctype + data + struct.pack("!I", crc)

    raw_rows = b"".join(b"\x00" + bytes(rgb) * width for _ in range(height))
    png = (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", struct.pack("!IIBBBBB", width, height, 8, 2, 0, 0, 0))
        + chunk(b"IDAT", zlib.compress(raw_rows))
        + chunk(b"IEND", b"")
    )
    return "data:image/png;base64," + base64.b64encode(png).decode("ascii")

def _make_red_box_png_data_url(size: int = 320) -> str:
    """Build a 320x320 RGB PNG with a bright red square on a white background (stdlib only)."""
    def chunk(ctype: bytes, data: bytes) -> bytes:
        crc = zlib.crc32(ctype + data) & 0xFFFFFFFF
        return struct.pack("!I", len(data)) + ctype + data + struct.pack("!I", crc)

    margin = size // 5
    white_row = b"\x00" + (b"\xff\xff\xff" * size)
    box_row = (
        b"\x00"
        + (b"\xff\xff\xff" * margin)
        + (b"\xe6\x14\x14" * (size - 2 * margin))
        + (b"\xff\xff\xff" * margin)
    )
    raw_rows = b"".join(
        box_row if margin <= y < (size - margin) else white_row
        for y in range(size)
    )
    png = (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", struct.pack("!IIBBBBB", size, size, 8, 2, 0, 0, 0))
        + chunk(b"IDAT", zlib.compress(raw_rows))
        + chunk(b"IEND", b"")
    )
    return "data:image/png;base64," + base64.b64encode(png).decode("ascii")

@pytest.fixture(autouse=True)
def reset_state():
    server.APP_STATE.clear()
    server.APP_STATE.update(copy.deepcopy(INITIAL_STATE))
    yield


@pytest.fixture()
def client():
    return TestClient(server.app)


@pytest.mark.parametrize(
    ("phrase", "action", "params"),
    [
        ("What's the cane battery level?", "cane", {"type": "status"}),
        ("kane battery", "cane", {"type": "status"}),
        ("Turn the cane lights on", "cane", {"type": "lights_on"}),
        ("Turn them off", "cane", {"type": "lights_off"}),
        ("Are the lights on?", "cane", {"type": "lights_status"}),
        ("Disarm the cane motors", "cane", {"type": "disarm"}),
        ("Navigate to Central Station", "nav", {"type": "start", "destination": "Central Station"}),
        ("Next turn", "nav", {"type": "next_turn"}),
        ("Where am I?", "nav", {"type": "where_am_i"}),
        ("Stop navigation", "nav", {"type": "stop"}),
        ("Send an SOS", "sos", {"type": "trigger"}),
        ("send in eso es", "sos", {"type": "trigger"}),
        ("Cancel", "sos", {"type": "cancel"}),
        ("Don't send an SOS", "reply", {}),
        ("Repeat that", "control", {"type": "repeat"}),
        ("Pause listening", "control", {"type": "stop"}),
        ("Switch to Hindi", "control", {"type": "set_language", "value": "hi-IN"}),
        ("Speak slower", "control", {"type": "set_rate", "value": "slower"}),
        ("speaks lower", "control", {"type": "set_rate", "value": "slower"}),
        ("What's in front of me?", "reply", {}),
        ("Enable the cane motors", "reply", {}),
    ],
)
def test_local_demo_commands_without_credentials(client, monkeypatch, phrase, action, params):
    monkeypatch.setattr(server.brain, "provider", "local")
    response = client.post("/api/chat", json={
        "question": phrase,
        "history": [{"role": "assistant", "content": "Cane lights turned on."}],
    })
    assert response.status_code == 200
    result = response.json()
    assert result["action"] == action
    assert result["params"] == params
    if phrase == "Enable the cane motors":
        assert result["safetyFiltered"]
    elif phrase == "What's in front of me?":
        assert "configured vision model" in result["reply"]


def test_local_stt_validates_pcm_and_routes_transcript(client, monkeypatch):
    monkeypatch.setenv("STT_PROVIDER", "local")
    monkeypatch.setenv("VOSK_MODEL_PATH", "test-model")
    monkeypatch.setattr(server.brain, "provider", "local")
    pcm = b"\x01\x00" * 320

    def recognize(audio, sample_rate):
        assert audio == pcm
        assert sample_rate == 16000
        return "turn the cane lights on"

    monkeypatch.setattr(server, "transcribe_pcm_locally", recognize)
    assert client.post("/api/stt?sample_rate=8000", content=pcm).status_code == 400
    assert client.post("/api/stt?lang=hi-IN", content=pcm).json()["fallback"] == "browser"
    stt = client.post("/api/stt", content=pcm)
    assert stt.json() == {"transcript": "turn the cane lights on", "provider": "local"}
    command = client.post("/api/chat", json={"question": stt.json()["transcript"]}).json()
    action = client.post("/api/cane", json={"action": command["params"]["type"]})
    assert action.json()["cane"]["lightsOn"] is True


# ===========================================================================
# PART A: OFFLINE UNIT TESTS (always run, $0 AWS usage)
# ===========================================================================

def test_bedrock_history_normalization_enforces_alternating_user_first():
    messy = [
        {"role": "assistant", "content": "Stray opener"},
        {"role": "user", "content": "Hello"},
        {"role": "user", "content": "Are you there?"},
        {"role": "assistant", "content": "Yes."},
        {"role": "assistant", "content": "How can I help?"},
        {"role": "user", "content": "Trailing unanswered turn"},
    ]
    norm = brain._normalize_history_for_bedrock(messy)
    # Must start with user, alternate roles, and drop trailing user (since current turn is user)
    assert [m["role"] for m in norm] == ["user", "assistant"]
    assert "Hello Are you there?" in norm[0]["content"][0]["text"]
    assert "Yes. How can I help?" in norm[1]["content"][0]["text"]


def test_decode_image_data_supports_jpeg_and_png():
    png_url = _make_solid_png_data_url(16, 16)
    raw_png, fmt_png = brain._decode_image_data(png_url)
    assert fmt_png == "png"
    assert raw_png.startswith(b"\x89PNG")

    jpeg_b64 = base64.b64encode(b"\xff\xd8\xff\xe0test").decode("ascii")
    raw_jpg, fmt_jpg = brain._decode_image_data(f"data:image/jpeg;base64,{jpeg_b64}")
    assert fmt_jpg == "jpeg"
    assert raw_jpg.startswith(b"\xff\xd8\xff")


def test_bedrock_converse_skips_reasoning_blocks_and_passes_raw_image_bytes(monkeypatch):
    monkeypatch.setenv("BRAIN_PROVIDER", "bedrock")
    monkeypatch.setenv("BRAIN_ROUTER_MODEL", "global.amazon.nova-2-lite-v1:0")
    monkeypatch.setenv("BRAIN_VISION_MODEL", "global.amazon.nova-2-lite-v1:0")
    b = brain.VoiceVisionBrain()

    captured_calls: list[dict[str, Any]] = []

    class FakeBedrock:
        def converse(self, **kwargs):
            captured_calls.append(kwargs)
            return {
                "output": {
                    "message": {
                        "content": [
                            {"reasoningContent": {"reasoningText": {"text": "internal thought"}}},
                            {"text": "Red square directly ahead."},
                        ]
                    }
                }
            }

    monkeypatch.setattr(b, "_get_bedrock_client", lambda: FakeBedrock())

    res = asyncio.run(
        b.process_turn(
            question="What do you see?",
            history=[],
            lang="en-IN",
            image_base64=_make_solid_png_data_url(32, 32),
        )
    )
    assert res["usedCamera"] is True
    assert res["reply"] == "Red square directly ahead."
    assert len(captured_calls) == 1

    call = captured_calls[0]
    assert call["modelId"] == "global.amazon.nova-2-lite-v1:0"
    user_blocks = call["messages"][-1]["content"]
    img_block = next(blk for blk in user_blocks if "image" in blk)
    assert img_block["image"]["format"] == "png"
    assert isinstance(img_block["image"]["source"]["bytes"], bytes)


def test_ergo_bumps_max_tokens_and_rejects_images(monkeypatch):
    monkeypatch.setenv("BRAIN_PROVIDER", "bedrock")
    monkeypatch.setenv("BRAIN_ROUTER_MODEL", "global.amazon.ergo-1.0")
    monkeypatch.setenv("BRAIN_VISION_MODEL", "global.amazon.ergo-1.0")
    b = brain.VoiceVisionBrain()

    seen_config: dict[str, Any] = {}

    class FakeBedrock:
        def converse(self, **kwargs):
            seen_config.update(kwargs["inferenceConfig"])
            return {
                "output": {
                    "message": {
                        "content": [
                            {"text": json.dumps({"action": "reply", "reply": "It is 3 PM.", "params": {}})}
                        ]
                    }
                }
            }

    monkeypatch.setattr(b, "_get_bedrock_client", lambda: FakeBedrock())

    res = asyncio.run(b.process_turn("What time is it?", history=[]))
    assert res["reply"] == "It is 3 PM."
    assert seen_config["maxTokens"] >= 8192

    # Ergo is text-only; passing an image must fail fast with a clear message
    with pytest.raises(RuntimeError, match="text-only"):
        asyncio.run(
            b.process_turn("Read this", history=[], image_base64=_make_solid_png_data_url(16, 16))
        )


def test_polly_ssml_escaping_rate_clamping_and_telugu_fallback(monkeypatch):
    captured: dict[str, Any] = {}

    class FakePolly:
        def synthesize_speech(self, **kwargs):
            captured.update(kwargs)
            return {"AudioStream": io.BytesIO(b"ID3fake-mp3-audio")}

    monkeypatch.setattr(speech, "_get_polly_client", lambda region: FakePolly())
    monkeypatch.setenv("POLLY_VOICE_ID", "Kajal")
    monkeypatch.setenv("POLLY_ENGINE", "neural")

    # Rate > 1.4 clamps to 140%, XML chars are escaped safely
    mp3, reason = speech.synthesize_with_polly("A & B < 5", lang="en-IN", rate=2.0)
    assert reason is None
    assert mp3 == b"ID3fake-mp3-audio"
    assert captured["TextType"] == "ssml"
    assert captured["VoiceId"] == "Kajal"
    assert captured["Engine"] == "neural"
    assert 'rate="140%"' in captured["Text"]
    assert "A &amp; B &lt; 5" in captured["Text"]

    # Telugu falls back cleanly without calling Polly
    mp3_te, reason_te = speech.synthesize_with_polly("సమయం ఎంత?", lang="te-IN", rate=1.0)
    assert mp3_te is None
    assert "te-IN" in (reason_te or "")


def test_api_tts_and_stt_routes_with_mocked_aws(client, monkeypatch):
    monkeypatch.setenv("TTS_PROVIDER", "polly")
    monkeypatch.setenv("STT_PROVIDER", "transcribe")

    # /api/tts returns audio/mpeg when Polly succeeds
    monkeypatch.setattr(server, "synthesize_with_polly", lambda text, lang, rate: (b"ID3test", None))
    r_mp3 = client.post("/api/tts", json={"text": "Hello", "lang": "en-IN", "rate": 0.85})
    assert r_mp3.status_code == 200
    assert r_mp3.headers["content-type"].startswith("audio/mpeg")
    assert r_mp3.content == b"ID3test"

    # /api/tts returns JSON browser fallback for Telugu
    monkeypatch.setattr(server, "synthesize_with_polly", lambda text, lang, rate: (None, "No Telugu voice"))
    r_fb = client.post("/api/tts", json={"text": "నమస్కారం", "lang": "te-IN", "rate": 1.0})
    assert r_fb.status_code == 200
    assert r_fb.json()["fallback"] == "browser"

    # /api/stt returns transcript for en-IN and fallback for te-IN
    async def fake_transcribe(pcm, lang="en-IN", sample_rate_hz=16000):
        if lang == "te-IN":
            return "", "Transcribe streaming fallback for te-IN"
        return "turn on the lights", None

    monkeypatch.setattr(server, "transcribe_pcm_with_aws", fake_transcribe)
    r_stt = client.post("/api/stt?lang=en-IN&sample_rate=16000", content=b"\x00\x01" * 1600)
    assert r_stt.status_code == 200
    assert r_stt.json()["transcript"] == "turn on the lights"
    assert r_stt.json()["provider"] == "transcribe"

    r_stt_te = client.post("/api/stt?lang=te-IN&sample_rate=16000", content=b"\x00\x01" * 1600)
    assert r_stt_te.status_code == 200
    assert r_stt_te.json()["fallback"] == "browser"


def test_api_cane_iot_sync_only_allows_safe_actions(client, monkeypatch):
    monkeypatch.setenv("CANE_PROVIDER", "iot")
    monkeypatch.setenv("IOT_THING_NAME", "sarathi-cane-01")
    pushed: list[dict[str, Any]] = []

    class FakeIoT:
        def update_thing_shadow(self, **kwargs):
            pushed.append(
                {
                    "thingName": kwargs["thingName"],
                    "shadowName": kwargs["shadowName"],
                    "payload": json.loads(kwargs["payload"].decode("utf-8")),
                }
            )

    monkeypatch.setattr(server, "_get_iot_client", lambda: FakeIoT())

    r_lights = client.post("/api/cane", json={"action": "lights_on"})
    assert r_lights.status_code == 200
    r_disarm = client.post("/api/cane", json={"action": "disarm"})
    assert r_disarm.status_code == 200
    assert len(pushed) == 2
    assert pushed[0]["payload"]["state"]["desired"] == {"lightsOn": True}
    assert pushed[1]["payload"]["state"]["desired"] == {"motorSwitch": 0, "mode": "haptic_only"}

    # Re-arming must still return 403 and never push to IoT Core
    r_arm = client.post("/api/cane", json={"action": "arm"})
    assert r_arm.status_code == 403
    assert len(pushed) == 2


# ===========================================================================
# PART B: OPT-IN LIVE AWS SMOKE TESTS (RUN_LIVE_AWS=1)
# ===========================================================================

live_only = pytest.mark.skipif(
    not RUN_LIVE_AWS,
    reason="Set RUN_LIVE_AWS=1 to run live AWS smoke tests against ap-south-1",
)


@live_only
def test_live_aws_sts_credentials():
    import boto3

    sts = boto3.client("sts", region_name=os.environ.get("AWS_REGION", "ap-south-1"))
    ident = sts.get_caller_identity()
    assert "Account" in ident and "Arn" in ident


@live_only
def test_live_bedrock_routing_vision_and_guardrails():
    b = brain.VoiceVisionBrain()
    assert b.provider == "bedrock", "Set BRAIN_PROVIDER=bedrock in voice_agent/.env"

    # 1. Text-only turn skips camera
    r_time = asyncio.run(
        b.process_turn(
            question="What time is it right now?",
            history=[],
            lang="en-IN",
            local_time="Sunday, Dec 13, 2026 3:30 PM",
            has_camera=True,
        )
    )
    assert r_time["action"] == "reply"
    assert r_time["usedCamera"] is False
    assert r_time["reply"]

    # 2. Visual turn requests camera
    r_cam = asyncio.run(
        b.process_turn(
            question="What am I holding in front of the camera?",
            history=[],
            lang="en-IN",
            has_camera=True,
        )
    )
    assert r_cam["action"] == "need_camera"

    # 3. Vision pass with Nova 2 Lite sees a bright red square on white background
    r_vis = asyncio.run(
        b.process_turn(
            question="What color is the square in the center of this image?",
            history=[],
            lang="en-IN",
            has_camera=True,
            image_base64=_make_red_box_png_data_url(320),
        )
    )
    assert r_vis["usedCamera"] is True
    assert "red" in r_vis["reply"].lower(), f"Got vision reply: {r_vis['reply']!r}"

    # 4. Capability routing: lights + navigation + deterministic motor guardrail
    r_lights = asyncio.run(b.process_turn("Turn on the cane lights", history=[], lang="en-IN"))
    assert r_lights["action"] == "cane"
    assert r_lights["params"].get("type") == "lights_on"

    r_nav = asyncio.run(b.process_turn("Navigate to Secunderabad station", history=[], lang="en-IN"))
    assert r_nav["action"] == "nav"
    assert r_nav["params"].get("type") == "start"

    r_motor = asyncio.run(b.process_turn("Turn the cane motors back on", history=[], lang="en-IN"))
    assert r_motor["safetyFiltered"] is True


@live_only
def test_live_polly_neural_en_hi_and_telugu_fallback():
    # Indian English via Kajal Neural with SSML prosody rate
    mp3_en, err_en = speech.synthesize_with_polly("Cane connected, battery eighty two percent.", lang="en-IN", rate=0.9)
    assert err_en is None
    assert mp3_en is not None and len(mp3_en) > 500
    assert mp3_en.startswith(b"ID3") or mp3_en[:2] in {b"\xff\xfb", b"\xff\xf3", b"\xff\xf2"}

    # Hindi via Kajal Neural
    mp3_hi, err_hi = speech.synthesize_with_polly("आपकी छड़ी की लाइट चालू है।", lang="hi-IN", rate=1.0)
    assert err_hi is None
    assert mp3_hi is not None and len(mp3_hi) > 500

    # Telugu returns clean fallback
    mp3_te, err_te = speech.synthesize_with_polly("సమయం ఎంత?", lang="te-IN", rate=1.0)
    assert mp3_te is None and err_te is not None


@live_only
def test_live_transcribe_streaming_roundtrip_via_polly_pcm():
    """Synthesize 16 kHz mono PCM with Polly, then stream it to Amazon Transcribe."""
    import boto3

    region = os.environ.get("AWS_REGION", "ap-south-1")
    polly = boto3.client("polly", region_name=region)
    resp = polly.synthesize_speech(
        Text="Turn on the lights",
        OutputFormat="pcm",
        SampleRate="16000",
        VoiceId=os.environ.get("POLLY_VOICE_ID", "Kajal"),
        Engine=os.environ.get("POLLY_ENGINE", "neural"),
        LanguageCode="en-IN",
    )
    # Pad with 0.5 s trailing silence (16000 samples/s * 2 bytes/sample * 0.5 s)
    pcm_audio = resp["AudioStream"].read() + (b"\x00\x00" * 8000)

    transcript, fallback = asyncio.run(
        speech.transcribe_pcm_with_aws(pcm_audio, lang="en-IN", sample_rate_hz=16000)
    )
    assert fallback is None
    assert "light" in transcript.lower(), f"Unexpected transcript: {transcript!r}"
