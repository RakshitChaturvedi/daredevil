"""FastAPI server for the Sarathi Voice Agent (Part 2: AWS Bedrock + Transcribe + Polly)."""

from __future__ import annotations

import asyncio
import json
import os
import time
from pathlib import Path
from typing import Any, Optional

from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env")

from brain import VoiceVisionBrain, apply_safety_filter  # noqa: E402
from navigation import Navigation, NavigationRequest, WalkingProvider  # noqa: E402
from speech import get_speech_config, synthesize_with_polly, transcribe_pcm_locally, transcribe_pcm_with_aws  # noqa: E402

app = FastAPI(title="Sarathi Voice Agent (AWS)")
brain = VoiceVisionBrain()
navigation = Navigation(WalkingProvider())

APP_STATE: dict[str, Any] = {
    "cane": {
        "connected": True,
        "batteryPct": 82,
        "batteryV": 5.95,
        "mode": "assisted",
        "motorSwitch": True,
        "fault": None,
        "lightsOn": False,
    },
    "sos": {
        "active": False,
        "lastDispatchedAt": None,
        "history": [],
    },
}

_IOT_CLIENT = None


def _get_iot_client():
    global _IOT_CLIENT
    if _IOT_CLIENT is None:
        import boto3

        _IOT_CLIENT = boto3.client("iot-data", region_name=os.environ.get("AWS_REGION", "ap-south-1"))
    return _IOT_CLIENT


async def _sync_cane_to_iot(desired_patch: dict[str, Any]) -> None:
    """When CANE_PROVIDER=iot, push safe desired state (disarm / lights) to AWS IoT Core Shadow."""
    if os.environ.get("CANE_PROVIDER", "mock").strip().lower() != "iot":
        return
    thing_name = os.environ.get("IOT_THING_NAME", "sarathi-cane-01").strip()
    payload = json.dumps({"state": {"desired": desired_patch}}).encode("utf-8")

    def _update():
        _get_iot_client().update_thing_shadow(
            thingName=thing_name,
            shadowName="safety-supervisor",
            payload=payload,
        )

    await asyncio.to_thread(_update)


class ChatRequest(BaseModel):
    question: str
    history: list[dict[str, str]] = []
    lang: str = "en-IN"
    localTime: Optional[str] = None
    hasCamera: bool = True
    imageBase64: Optional[str] = None


class TTSRequest(BaseModel):
    text: str
    lang: str = "en-IN"
    rate: float = 1.0


class CaneActionRequest(BaseModel):
    action: str
    patch: Optional[dict[str, Any]] = None


class SosActionRequest(BaseModel):
    action: str
    lat: Optional[float] = None
    lng: Optional[float] = None
    imageBase64: Optional[str] = None


async def _reverse_geocode(lat: float, lng: float) -> Optional[str]:
    try:
        return await navigation.provider.reverse((lng, lat))
    except Exception:
        return None


@app.get("/api/config")
async def api_config() -> dict[str, Any]:
    speech_cfg = get_speech_config()
    return {
        **speech_cfg,
        "brainProvider": brain.provider,
        "routerModel": brain.router_model,
        "visionModel": brain.vision_model,
        "brainConfigured": brain.is_configured(),
        "caneProvider": os.environ.get("CANE_PROVIDER", "mock").strip().lower(),
    }


@app.get("/api/state")
async def api_state() -> dict[str, Any]:
    return {**APP_STATE, "nav": navigation.state}


@app.post("/api/stt")
async def api_stt(
    request: Request,
    lang: str = Query(default="en-IN"),
    sample_rate: int = Query(default=16000),
) -> dict[str, Any]:
    cfg = get_speech_config()
    provider = cfg["sttProvider"]
    if provider not in {"local", "transcribe"}:
        return {"transcript": "", "fallback": "browser", "reason": "STT_PROVIDER is set to browser"}
    if provider == "local" and lang not in cfg["localSttLangs"]:
        return {"transcript": "", "fallback": "browser", "reason": "Local speech model is unavailable for this language"}

    pcm_bytes = await request.body()
    if not pcm_bytes:
        return {"transcript": ""}
    if provider == "local":
        if sample_rate != 16000 or len(pcm_bytes) % 2 or len(pcm_bytes) > 30 * 16000 * 2:
            raise HTTPException(status_code=400, detail="Expected up to 30 seconds of 16 kHz mono PCM16 audio")
        try:
            transcript = await asyncio.to_thread(transcribe_pcm_locally, pcm_bytes, sample_rate)
        except Exception as exc:
            raise HTTPException(status_code=503, detail="Could not load or run the local speech model") from exc
        return {"transcript": transcript, "provider": "local"}

    try:
        transcript, fallback_reason = await transcribe_pcm_with_aws(
            pcm_bytes, lang=lang, sample_rate_hz=sample_rate
        )
        if fallback_reason:
            return {"transcript": "", "fallback": "browser", "reason": fallback_reason}
        return {"transcript": transcript, "provider": "transcribe"}
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Transcribe error: {exc}") from exc


@app.post("/api/tts")
async def api_tts(req: TTSRequest) -> Response:
    cfg = get_speech_config()
    if cfg["ttsProvider"] != "polly":
        return JSONResponse({"fallback": "browser", "reason": "TTS_PROVIDER is set to browser"})

    try:
        mp3_bytes, fallback_reason = await asyncio.to_thread(
            synthesize_with_polly, req.text, req.lang, req.rate
        )
    except Exception as exc:
        return JSONResponse({"fallback": "browser", "reason": f"Polly unavailable: {exc}"})

    if mp3_bytes is None:
        return JSONResponse({"fallback": "browser", "reason": fallback_reason})

    return Response(content=mp3_bytes, media_type="audio/mpeg")


@app.post("/api/chat")
async def api_chat(req: ChatRequest) -> dict[str, Any]:
    try:
        device_context = {
            "cane": APP_STATE["cane"],
            "nav": {
                "active": navigation.state["active"],
                "destination": navigation.state["destination"],
                "etaMin": navigation.state["etaMin"],
            },
            "sosActive": APP_STATE["sos"]["active"],
        }
        return await brain.process_turn(
            question=req.question,
            history=req.history,
            lang=req.lang,
            local_time=req.localTime,
            has_camera=req.hasCamera,
            image_base64=req.imageBase64,
            device_context=device_context,
        )
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc


@app.post("/api/cane")
async def api_cane(req: CaneActionRequest) -> dict[str, Any]:
    cane = APP_STATE["cane"]

    if req.action == "arm":
        raise HTTPException(
            status_code=403,
            detail="Motors cannot be armed by voice. Use the physical cane handle switch.",
        )

    if os.getenv("CANE_PROVIDER") == "offline":
        return {"cane": cane, "spoken": "Your cane is offline. No command was sent."}

    if req.action == "disarm":
        cane["mode"] = "haptic_only"
        cane["motorSwitch"] = False
        await _sync_cane_to_iot({"motorSwitch": 0, "mode": "haptic_only"})
        return {"cane": cane, "spoken": "Motors disarmed. Cane is now in haptic-only mode."}

    if req.action == "lights_on":
        cane["lightsOn"] = True
        await _sync_cane_to_iot({"lightsOn": True})
        return {"cane": cane, "spoken": "Cane lights turned on."}

    if req.action == "lights_off":
        cane["lightsOn"] = False
        await _sync_cane_to_iot({"lightsOn": False})
        return {"cane": cane, "spoken": "Cane lights turned off."}

    if req.action == "lights_status":
        state_word = "on" if cane["lightsOn"] else "off"
        return {"cane": cane, "spoken": f"Your lights are currently {state_word}."}

    if req.action == "status":
        if not cane["connected"]:
            spoken = "Your cane is not connected right now."
        else:
            mode_txt = "assisted steering" if cane["mode"] == "assisted" else "haptic-only"
            light_txt = "on" if cane["lightsOn"] else "off"
            fault_txt = f" Alert: {cane['fault'].replace('_', ' ')}." if cane["fault"] else ""
            spoken = (
                f"Cane connected, battery {cane['batteryPct']} percent, "
                f"{mode_txt} mode, lights {light_txt}.{fault_txt}"
            )
        return {"cane": cane, "spoken": spoken}

    if req.action == "sim_update" and req.patch:
        for key in ("connected", "batteryPct", "mode", "fault", "lightsOn"):
            if key in req.patch:
                cane[key] = req.patch[key]
        return {"cane": cane, "spoken": ""}

    raise HTTPException(status_code=400, detail=f"Unsupported cane action: {req.action}")


@app.post("/api/nav")
async def api_nav(req: NavigationRequest) -> dict[str, Any]:
    if req.action == "start":
        result = await navigation.start(req)
    elif req.action == "select":
        result = await navigation.select(req)
    elif req.action == "position":
        result = await navigation.position(req)
    elif req.action == "gps_lost":
        result = navigation.lost()
    elif req.action == "next_turn":
        result = navigation.result(navigation.instruction(upcoming=True))
    elif req.action == "stop":
        result = navigation.stop()
    else:
        fix = req.fix()
        if not fix:
            return navigation.result("Precise GPS is unavailable right now. Check your location permission and try again.")
        lng, lat = fix
        cloud_geocoding = brain.provider != "local" or os.getenv("NAV_REVERSE_GEOCODE") == "1"
        place = await _reverse_geocode(lat, lng) if cloud_geocoding else None
        result = navigation.result(f"You are near {place}." if place else f"GPS locked near {lat:.4f}, {lng:.4f}.")
    if result["spoken"]:
        result["spoken"], _ = apply_safety_filter(result["spoken"], "en-IN")
    return result


@app.post("/api/sos")
async def api_sos(req: SosActionRequest) -> dict[str, Any]:
    sos = APP_STATE["sos"]
    if req.action == "cancel":
        sos["active"] = False
        return {"sos": sos, "spoken": "SOS cancelled."}

    if req.action == "dispatch":
        ts = int(time.time())
        record = {
            "ts": ts,
            "lat": req.lat,
            "lng": req.lng,
            "cane": dict(APP_STATE["cane"]),
            "hasSnapshot": bool(req.imageBase64),
        }
        sos["active"] = True
        sos["lastDispatchedAt"] = ts
        sos["history"].append(record)
        del sos["history"][:-10]
        return {"sos": sos, "spoken": "Demo SOS recorded. No emergency message was sent."}

    raise HTTPException(status_code=400, detail=f"Unsupported sos action: {req.action}")


app.mount("/static", StaticFiles(directory=str(BASE_DIR / "static")), name="static")


@app.get("/")
async def index() -> FileResponse:
    return FileResponse(BASE_DIR / "static" / "index.html")
