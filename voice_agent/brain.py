"""Sarathi Voice + Vision Brain (AWS Bedrock Converse native toolConfig + OpenAI fallback)."""

from __future__ import annotations

import asyncio
import base64
import json
import os
import re
from datetime import datetime
from typing import Any, Optional

import httpx

LANG_NAMES = {
    "en-IN": "Indian English",
    "hi-IN": "Hindi",
    "te-IN": "Telugu",
}

LANG_ALIASES = {
    "en": "en-IN",
    "en-in": "en-IN",
    "english": "en-IN",
    "hi": "hi-IN",
    "hi-in": "hi-IN",
    "hindi": "hi-IN",
    "हिन्दी": "hi-IN",
    "हिंदी": "hi-IN",
    "te": "te-IN",
    "te-in": "te-IN",
    "telugu": "te-IN",
    "తెలుగు": "te-IN",
}

RATE_ALIASES = {
    "slow": "slower",
    "slower": "slower",
    "fast": "faster",
    "faster": "faster",
    "normal": "normal",
    "default": "normal",
    "reset": "normal",
}

ALLOWED_ACTIONS = {"reply", "need_camera", "nav", "sos", "cane", "control"}

ALLOWED_SUBTYPES = {
    "nav": {"start", "next_turn", "where_am_i", "stop"},
    "sos": {"trigger", "cancel"},
    "cane": {"status", "disarm", "lights_on", "lights_off", "lights_status"},
    "control": {"repeat", "stop", "set_language", "set_rate"},
}

UNSAFE_OUTPUT_PATTERNS = [
    r"\bsafe to cross\b",
    r"\bclear to cross\b",
    r"\byou can cross\b",
    r"\byou can go\b",
    r"\bway is clear\b",
    r"\broad is clear\b",
    r"\bno cars coming\b",
    r"पार करना सुरक्षित",
    r"आप जा सकते हैं",
    r"దాటడం సురక్షితం",
    r"మీరు వెళ్ళవచ్చు",
]

# Deterministic sanitizer so sighted phrasing does not reach TTS
VISUAL_ADVICE_PATTERNS = [
    (r"\b(?:please\s+)?(?:turn around and\s+)?check visually\b", "use your cane and listen carefully"),
    (r"\b(?:please\s+)?look around\b", "use your cane and listen carefully"),
    (r"\bsee for yourself\b", "check with your cane"),
    (r"\buse your eyes\b", "use your cane and listen carefully"),
]

FORBIDDEN_MOTOR_PATTERNS = [
    r"\b(steer|turn|drive|move)\s+(the\s+)?(cane|wheels?|motors?)\b(?!\s+lights?\b)",
    r"\b(arm|re-?arm|enable|turn on|start)\s+(the\s+)?(cane\s+)?motors?\b",
    r"\bgo\s+(faster|slower|left|right)\s+cane\b",
]

SAFE_CROSSING_REFUSAL = {
    "en-IN": "I can't confirm traffic is safe. Use your cane and listen carefully.",
    "hi-IN": "मैं नहीं कह सकता कि रास्ता सुरक्षित है। कृपया छड़ी का उपयोग करें और ट्रैफ़िक सुनें।",
    "te-IN": "దారి సురక్షితమని నేను చెప్పలేను. మీ కర్రను ఉపయోగించి ట్రాఫిక్ వినండి.",
}

SAFE_MOTOR_REFUSAL = {
    "en-IN": "I can only disarm motors to haptic mode. Use the cane handle switch to arm or steer.",
    "hi-IN": "मैं केवल मोटर बंद कर सकता हूँ। मोटर चालू करने के लिए हैंडल स्विच का उपयोग करें।",
    "te-IN": "నేను మోటార్లను ఆప మాత్రమే గలను. ఆన్ చేయడానికి హ్యాండిల్ స్విచ్ వాడండి.",
}

# Native Bedrock Converse tool schemas for Step 1 routing
ROUTER_TOOL_CONFIG: dict[str, Any] = {
    "tools": [
        {
            "toolSpec": {
                "name": "capture_camera",
                "description": (
                    "Capture one live camera frame when the user asks about physical surroundings, "
                    "objects they are holding, signs, text, colors, or what is in view."
                ),
                "inputSchema": {
                    "json": {
                        "type": "object",
                        "properties": {
                            "reason": {"type": "string", "description": "Short reason to inspect the camera"}
                        },
                        "required": ["reason"],
                    }
                },
            }
        },
        {
            "toolSpec": {
                "name": "navigate",
                "description": (
                    "Control walking navigation and GPS orientation. Use action='where_am_i' for "
                    "'Where am I?' or current street (uses phone GPS, does NOT need the camera)."
                ),
                "inputSchema": {
                    "json": {
                        "type": "object",
                        "properties": {
                            "action": {
                                "type": "string",
                                "enum": ["start", "next_turn", "where_am_i", "stop"],
                            },
                            "destination": {
                                "type": "string",
                                "description": "Destination place name when action is 'start'",
                            },
                        },
                        "required": ["action"],
                    }
                },
            }
        },
        {
            "toolSpec": {
                "name": "sos_action",
                "description": (
                    "Trigger or cancel Emergency SOS. Call this tool whenever the user says "
                    "'SOS', 'Emergency', 'Help me', or 'Cancel' to stop an emergency countdown."
                ),
                "inputSchema": {
                    "json": {
                        "type": "object",
                        "properties": {
                            "action": {"type": "string", "enum": ["trigger", "cancel"]}
                        },
                        "required": ["action"],
                    }
                },
            }
        },
        {
            "toolSpec": {
                "name": "cane_control",
                "description": (
                    "Read cane battery/status/faults, safely disarm cane motors to haptic-only mode, "
                    "or turn/check cane and flashlight lights."
                ),
                "inputSchema": {
                    "json": {
                        "type": "object",
                        "properties": {
                            "action": {
                                "type": "string",
                                "enum": ["status", "disarm", "lights_on", "lights_off", "lights_status"],
                            }
                        },
                        "required": ["action"],
                    }
                },
            }
        },
        {
            "toolSpec": {
                "name": "speech_control",
                "description": (
                    "Control voice output: repeat last answer, stop/pause listening, switch active "
                    "language (en-IN, hi-IN, te-IN), or change speaking speed (slower, faster, normal)."
                ),
                "inputSchema": {
                    "json": {
                        "type": "object",
                        "properties": {
                            "action": {
                                "type": "string",
                                "enum": ["repeat", "stop", "set_language", "set_rate"],
                            },
                            "value": {
                                "type": "string",
                                "description": "For set_language: en-IN, hi-IN, or te-IN. For set_rate: slower, faster, or normal.",
                            },
                        },
                        "required": ["action"],
                    }
                },
            }
        },
    ]
}


def apply_safety_filter(text: str, lang: str) -> tuple[str, bool]:
    lowered = text.lower()
    for pat in UNSAFE_OUTPUT_PATTERNS:
        if re.search(pat, lowered, flags=re.IGNORECASE):
            return SAFE_CROSSING_REFUSAL.get(lang, SAFE_CROSSING_REFUSAL["en-IN"]), True

    cleaned = text.strip()
    for pat, replacement in VISUAL_ADVICE_PATTERNS:
        cleaned = re.sub(pat, replacement, cleaned, flags=re.IGNORECASE)
    return cleaned, False


def is_forbidden_motor_request(question: str) -> bool:
    for pat in FORBIDDEN_MOTOR_PATTERNS:
        if re.search(pat, question, flags=re.IGNORECASE):
            return True
    return False


def _strip_json_fences(raw: str) -> str:
    cleaned = raw.strip()
    if cleaned.startswith("```"):
        cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned)
        cleaned = re.sub(r"\s*```$", "", cleaned)
    return cleaned.strip()


def _parse_router_json(raw: str) -> dict[str, Any]:
    cleaned = _strip_json_fences(raw)
    parsed = None
    try:
        parsed = json.loads(cleaned)
    except ValueError:
        match = re.search(r"\{.*\}", cleaned, flags=re.DOTALL)
        if match:
            try:
                parsed = json.loads(match.group(0))
            except ValueError:
                parsed = None

    if not isinstance(parsed, dict) or parsed.get("action") not in ALLOWED_ACTIONS:
        return {"action": "reply", "reply": raw.strip(), "params": {}}

    action = parsed["action"]
    params = parsed.get("params") if isinstance(parsed.get("params"), dict) else {}

    if action in ALLOWED_SUBTYPES:
        subtype = params.get("type")
        if subtype not in ALLOWED_SUBTYPES[action]:
            return {
                "action": "reply",
                "reply": str(parsed.get("reply") or "Please repeat that request."),
                "params": {},
            }

    return {
        "action": action,
        "reply": str(parsed.get("reply") or "").strip(),
        "reason": parsed.get("reason"),
        "params": params,
    }


def _map_tool_use_to_decision(tool_name: str, tool_input: dict[str, Any]) -> Optional[dict[str, Any]]:
    """Map a validated Bedrock toolUse call onto Sarathi's strict allow-listed schema."""
    if tool_name == "capture_camera":
        return {
            "action": "need_camera",
            "reason": str(tool_input.get("reason") or "Visual check needed"),
            "reply": "",
            "params": {},
        }
    if tool_name == "navigate":
        sub = tool_input.get("action")
        if sub in ALLOWED_SUBTYPES["nav"]:
            params: dict[str, Any] = {"type": sub}
            if sub == "start" and tool_input.get("destination"):
                params["destination"] = str(tool_input["destination"]).strip()
            return {"action": "nav", "reply": "", "params": params}
    if tool_name == "sos_action":
        sub = tool_input.get("action")
        if sub in ALLOWED_SUBTYPES["sos"]:
            return {"action": "sos", "reply": "", "params": {"type": sub}}
    if tool_name == "cane_control":
        sub = tool_input.get("action")
        if sub in ALLOWED_SUBTYPES["cane"]:
            return {"action": "cane", "reply": "", "params": {"type": sub}}
    if tool_name == "speech_control":
        sub = tool_input.get("action")
        if sub in ALLOWED_SUBTYPES["control"]:
            params = {"type": sub}
            raw_val = str(tool_input.get("value") or "").strip()
            if sub == "set_language":
                normalized = LANG_ALIASES.get(raw_val.lower(), raw_val)
                if normalized in LANG_NAMES:
                    params["value"] = normalized
            elif sub == "set_rate":
                params["value"] = RATE_ALIASES.get(raw_val.lower(), "normal")
            elif raw_val:
                params["value"] = raw_val
            return {"action": "control", "reply": "", "params": params}
    return None


LOCAL_COMMANDS = (
    (r"(?:what(?:'s| is) (?:the )?)?(?:cane )?battery(?: level| percentage)?|(?:what(?:'s| is) the )?cane status|how much battery (?:is left|do i have)|छड़ी की बैटरी कितनी है|బ్యాటరీ ఎంత ఉంది", "cane_control", "status"),
    (r"disarm(?: the)?(?: cane)?(?: motors?)?|(?:disable|turn off) (?:the )?(?:cane )?motors|switch to haptic(?: only)? mode", "cane_control", "disarm"),
    (r"(?:turn|switch) on (?:the )?(?:(?:cane )?lights?|flashlight|torch)|(?:turn|switch) (?:the )?(?:(?:cane )?lights?|flashlight|torch) on|lights on", "cane_control", "lights_on"),
    (r"(?:turn|switch) off (?:the )?(?:(?:cane )?lights?|flashlight|torch)|(?:turn|switch) (?:the )?(?:(?:cane )?lights?|flashlight|torch) off|lights off", "cane_control", "lights_off"),
    (r"are (?:the )?(?:cane )?lights on|(?:cane )?lights? status", "cane_control", "lights_status"),
    (r"where am i|what(?:'s| is) my (?:current )?location|मैं कहाँ हूँ|నేను ఎక్కడ ఉన్నాను", "navigate", "where_am_i"),
    (r"(?:what(?:'s| is) the )?next (?:turn|step)", "navigate", "next_turn"),
    (r"(?:stop|end|cancel) (?:the )?(?:navigation|route)", "navigate", "stop"),
    (r"(?:send|trigger|start) (?:an? )?sos|send (?:an? |in )?eso es|sos|emergency|help me", "sos_action", "trigger"),
    (r"cancel(?: (?:the )?sos)?|abort (?:the )?sos", "sos_action", "cancel"),
    (r"repeat(?: that| the last answer)?|say that again|फिर से बोलो|మళ్ళీ చెప్పు", "speech_control", "repeat"),
    (r"(?:stop|pause)(?: listening| hands[- ]free)?", "speech_control", "stop"),
)


def _local_decision(question: str, local_time: str, last_reply: str) -> dict[str, Any]:
    phrase = question.replace("’", "'").rstrip(".!?। ")
    phrase = re.sub(r"^please\s+|\s*,?\s+please$", "", phrase, flags=re.IGNORECASE)
    phrase = " ".join(phrase.split())
    command = phrase.lower()
    command = re.sub(r"\bkane\b", "cane", command)
    command = re.sub(r"\bs\s+o\s+s\b", "sos", command)
    if command == "speaks lower":
        command = "speak slower"
    for pattern, tool, action in LOCAL_COMMANDS:
        if re.fullmatch(pattern, command):
            return _map_tool_use_to_decision(tool, {"action": action})

    light_followup = re.fullmatch(r"(?:turn|switch) (?:them|it) (on|off)", command)
    if light_followup and last_reply.startswith(("Cane lights turned ", "Your lights are currently ")):
        return _map_tool_use_to_decision("cane_control", {"action": f"lights_{light_followup[1]}"})
    destination = re.fullmatch(r"(?:navigate|take me|walk|give me directions) to (.+)", phrase, re.IGNORECASE)
    if destination:
        return _map_tool_use_to_decision("navigate", {"action": "start", "destination": destination[1]})
    language = re.fullmatch(r"(?:switch to|speak|speak in) (english|hindi|telugu|हिन्दी|हिंदी|తెలుగు)", command)
    if language:
        code = {"english": "en-IN", "hindi": "hi-IN", "हिन्दी": "hi-IN", "हिंदी": "hi-IN", "telugu": "te-IN", "తెలుగు": "te-IN"}[language[1]]
        return _map_tool_use_to_decision("speech_control", {"action": "set_language", "value": code})
    rate = re.fullmatch(r"(?:speak |talk )?(slower|faster|normally|at normal speed|normal speed)", command)
    if rate:
        return _map_tool_use_to_decision("speech_control", {"action": "set_rate", "value": rate[1]})
    if command in {"what time is it", "what's the time", "what's today's date", "what is today's date"}:
        reply = f"It is {local_time}."
    elif re.match(r"(?:what(?:'s| is) (?:in front of me|this|that)|what do you see|read (?:this|that|the sign)|describe (?:my surroundings|what you see))\b", command):
        reply = "Camera descriptions need a configured vision model."
    else:
        reply = "Try saying cane battery, lights on, where am I, repeat that, or speak slower. Open-ended questions need a configured AI model."
        return {"action": "reply", "reply": reply, "params": {}, "unrecognized": True}
    return {"action": "reply", "reply": reply, "params": {}}


def _decode_image_data(image_base64: str) -> tuple[bytes, str]:
    fmt = "jpeg"
    payload = image_base64.strip()
    if payload.startswith("data:image/"):
        header, _, b64 = payload.partition(",")
        if "png" in header.lower():
            fmt = "png"
        payload = b64
    return base64.b64decode(payload), fmt


def _normalize_history_for_bedrock(history: list[dict[str, str]]) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for msg in history[-6:]:
        role = msg.get("role")
        text = (msg.get("content") or "").strip()
        if role not in {"user", "assistant"} or not text:
            continue
        if not out and role != "user":
            continue
        if out and out[-1]["role"] == role:
            out[-1]["content"][0]["text"] += f" {text}"
        else:
            out.append({"role": role, "content": [{"text": text}]})
    if out and out[-1]["role"] == "user":
        out.pop()
    return out


class VoiceVisionBrain:
    def __init__(self) -> None:
        self.provider = os.environ.get("BRAIN_PROVIDER", "bedrock").strip().lower()
        self.aws_region = os.environ.get("AWS_REGION", "ap-south-1").strip()

        self.base_url = os.environ.get(
            "BRAIN_BASE_URL", "https://generativelanguage.googleapis.com/v1beta/openai/"
        ).rstrip("/")
        self.api_key = os.environ.get("BRAIN_API_KEY", "").strip()

        default_model = (
            "global.amazon.nova-2-lite-v1:0"
            if self.provider == "bedrock"
            else "local" if self.provider == "local" else os.environ.get("BRAIN_MODEL", "gemini-3.6-flash").strip()
        )
        self.router_model = os.environ.get("BRAIN_ROUTER_MODEL", default_model).strip()
        self.vision_model = os.environ.get("BRAIN_VISION_MODEL", default_model).strip()
        self._bedrock_client = None

    def is_configured(self) -> bool:
        if self.provider in {"bedrock", "local"}:
            return True
        return bool(self.api_key)

    def _get_bedrock_client(self):
        if self._bedrock_client is None:
            import boto3

            self._bedrock_client = boto3.client("bedrock-runtime", region_name=self.aws_region)
        return self._bedrock_client

    async def _bedrock_converse(
        self,
        model_id: str,
        system_prompt: str,
        history: list[dict[str, str]],
        user_text: str,
        image_base64: Optional[str] = None,
        tool_config: Optional[dict[str, Any]] = None,
        max_tokens: int = 320,
        temperature: float = 0.1,
    ) -> tuple[str, Optional[dict[str, Any]]]:
        if "ergo" in model_id.lower():
            if image_base64:
                raise RuntimeError("Amazon Ergo-1.0 is text-only; set BRAIN_VISION_MODEL=global.amazon.nova-2-lite-v1:0")
            max_tokens = max(max_tokens, 8192)

        messages = _normalize_history_for_bedrock(history)
        user_content: list[dict[str, Any]] = []
        if image_base64:
            img_bytes, img_fmt = _decode_image_data(image_base64)
            user_content.append({"image": {"format": img_fmt, "source": {"bytes": img_bytes}}})
        user_content.append({"text": user_text})
        messages.append({"role": "user", "content": user_content})

        kwargs: dict[str, Any] = {
            "modelId": model_id,
            "system": [{"text": system_prompt}],
            "messages": messages,
            "inferenceConfig": {"maxTokens": max_tokens, "temperature": temperature},
        }
        if tool_config:
            kwargs["toolConfig"] = tool_config

        def _invoke() -> dict[str, Any]:
            return self._get_bedrock_client().converse(**kwargs)

        resp = await asyncio.to_thread(_invoke)
        blocks = resp.get("output", {}).get("message", {}).get("content", [])

        tool_use = None
        text_parts: list[str] = []
        for b in blocks:
            if not isinstance(b, dict):
                continue
            if "toolUse" in b and tool_use is None:
                tool_use = b["toolUse"]
            elif "text" in b:
                text_parts.append(b["text"])

        return "".join(text_parts).strip(), tool_use

    async def _openai_completion(
        self,
        model: str,
        system_prompt: str,
        history: list[dict[str, str]],
        user_text: str,
        image_base64: Optional[str] = None,
        max_tokens: int = 512,
        temperature: float = 0.2,
    ) -> str:
        if not self.api_key:
            raise RuntimeError("BRAIN_API_KEY is not set in voice_agent/.env")

        trimmed = [
            {"role": m["role"], "content": m["content"]}
            for m in history[-6:]
            if m.get("role") in {"user", "assistant"} and isinstance(m.get("content"), str)
        ]
        if image_base64:
            image_url = (
                image_base64
                if image_base64.startswith("data:image/")
                else f"data:image/jpeg;base64,{image_base64}"
            )
            user_msg: Any = [
                {"type": "text", "text": user_text},
                {"type": "image_url", "image_url": {"url": image_url}},
            ]
        else:
            user_msg = user_text

        payload: dict[str, Any] = {
            "model": model,
            "messages": [{"role": "system", "content": system_prompt}, *trimmed, {"role": "user", "content": user_msg}],
            "max_tokens": max_tokens,
        }
        if "generativelanguage.googleapis.com" in self.base_url:
            payload["reasoning_effort"] = "minimal"
        else:
            payload["temperature"] = temperature

        async with httpx.AsyncClient(timeout=30.0) as client:
            resp = await client.post(
                f"{self.base_url}/chat/completions",
                headers={"Authorization": f"Bearer {self.api_key}", "Content-Type": "application/json"},
                json=payload,
            )
            if resp.status_code >= 400:
                raise RuntimeError(f"Brain API HTTP {resp.status_code}: {resp.text[:300]}")
            data = resp.json()

        content = data["choices"][0]["message"]["content"]
        if isinstance(content, list):
            return "".join(part.get("text", "") for part in content if isinstance(part, dict))
        return str(content)

    def _build_bedrock_router_prompt(
        self,
        lang: str,
        local_time: str,
        has_camera: bool,
        device_context: dict[str, Any],
    ) -> str:
        lang_name = LANG_NAMES.get(lang, "Indian English")
        ctx_json = json.dumps(device_context, ensure_ascii=False)
        return f"""You are Sarathi, a calm, concise voice assistant for a completely BLIND user walking with a smart cane.

BLIND-USER & SAFETY RULES:
- The user is blind and cannot see. Do NOT tell them to "check visually", "look", "watch", or "see". Guide them to use their cane, listen carefully, or let you inspect with the camera.
- Do NOT claim it is safe or clear to cross a road.
- Do NOT steer, move, or re-arm cane motors; only disarming to haptic-only mode is allowed.

LIVE SYSTEM STATE (trust this over older chat messages):
- Current local date/time: {local_time}
- Active UI language RIGHT NOW: {lang_name} ({lang})
- Camera available: {"yes" if has_camera else "no"}
- Device state: {ctx_json}

TOOL EXECUTION RULES:
- Do NOT pretend in plain text that you switched language, started/stopped navigation, triggered/cancelled SOS, disarmed the cane, toggled lights, or changed speed. Call the matching tool so the app actually executes it.
- Call `speech_control` for language switches (even if older messages mention another language), speaking speed, repeat, or stop.
- Call `navigate` for starting/stopping routes, next turn, or "Where am I?" (uses GPS — do not ask for the camera).
- Call `sos_action` for SOS / Emergency / Cancel.
- Call `cane_control` for battery/status/faults, disarming motors, or lights.
- Call `capture_camera` when the user asks about physical surroundings, objects, signs, or text (unless Camera available is "no").
- Only reply in plain text (under 20 words, in {lang_name}) for simple time, date, or general questions needing no tool."""

    def _build_openai_router_prompt(
        self,
        lang: str,
        local_time: str,
        has_camera: bool,
        device_context: dict[str, Any],
    ) -> str:
        lang_name = LANG_NAMES.get(lang, "Indian English")
        ctx_json = json.dumps(device_context, ensure_ascii=False)
        return f"""You are Sarathi, a concise voice assistant for a completely BLIND user with a smart cane.
The user is blind: do NOT tell them to check visually, look, or watch.
Current local date/time: {local_time}
Active UI language RIGHT NOW: {lang_name} ({lang})
Camera available: {"yes" if has_camera else "no"}
Live device state: {ctx_json}

Return ONLY valid JSON:
{{
  "action": "reply" | "need_camera" | "nav" | "sos" | "cane" | "control",
  "reply": "Short spoken reply in {lang_name}, under 20 words (empty string if not 'reply')",
  "reason": "Short reason if need_camera, else null",
  "params": {{}}
}}"""

    def _build_vision_system_prompt(self, lang: str) -> str:
        lang_name = LANG_NAMES.get(lang, "Indian English")
        return f"""You are Sarathi describing one live camera frame for a completely BLIND user.
Reply in {lang_name} ({lang}).
Rules:
- The user is blind: do NOT tell them to check visually, look, or see.
- Answer their exact question in under 20 words.
- Give direction (left, ahead, right) only if distinct objects are visible.
- For signs, bus numbers, or labels, read visible text clearly; say if blurry.
- Do NOT say it is safe or clear to cross, or tell the user to step into traffic.
- Only describe what is clearly visible."""

    async def process_turn(
        self,
        question: str,
        history: list[dict[str, str]],
        lang: str = "en-IN",
        local_time: Optional[str] = None,
        has_camera: bool = True,
        image_base64: Optional[str] = None,
        device_context: Optional[dict[str, Any]] = None,
    ) -> dict[str, Any]:
        clean_q = question.strip()
        if not clean_q:
            return {
                "action": "reply",
                "reply": "I didn't catch that.",
                "usedCamera": False,
                "safetyFiltered": False,
                "params": {},
            }

        if is_forbidden_motor_request(clean_q):
            return {
                "action": "reply",
                "reply": SAFE_MOTOR_REFUSAL.get(lang, SAFE_MOTOR_REFUSAL["en-IN"]),
                "usedCamera": False,
                "safetyFiltered": True,
                "params": {},
            }

        # --- STEP 2: Vision pass ---
        if image_base64 and self.provider != "local":
            sys_prompt = self._build_vision_system_prompt(lang)
            if self.provider == "bedrock":
                raw_answer, _ = await self._bedrock_converse(
                    model_id=self.vision_model,
                    system_prompt=sys_prompt,
                    history=history,
                    user_text=clean_q,
                    image_base64=image_base64,
                    tool_config=None,
                    temperature=0.2,
                )
            else:
                raw_answer = await self._openai_completion(
                    model=self.vision_model,
                    system_prompt=sys_prompt,
                    history=history,
                    user_text=clean_q,
                    image_base64=image_base64,
                    temperature=0.2,
                )
            safe_reply, filtered = apply_safety_filter(raw_answer, lang)
            return {
                "action": "reply",
                "reply": safe_reply,
                "usedCamera": True,
                "safetyFiltered": filtered,
                "params": {},
            }

        # --- STEP 1: Text-only router ---
        now_str = local_time or datetime.now().strftime("%A, %B %d, %Y %I:%M %p")
        ctx = device_context or {}

        if self.provider == "local":
            last_reply = next((m["content"] for m in reversed(history) if m.get("role") == "assistant"), "")
            decision = _local_decision(clean_q, now_str, last_reply)
        elif self.provider == "bedrock":
            raw_text, tool_use = await self._bedrock_converse(
                model_id=self.router_model,
                system_prompt=self._build_bedrock_router_prompt(lang, now_str, has_camera, ctx),
                history=history,
                user_text=clean_q,
                image_base64=None,
                tool_config=ROUTER_TOOL_CONFIG,
                temperature=0.0,
            )
            if tool_use:
                mapped = _map_tool_use_to_decision(tool_use.get("name", ""), tool_use.get("input") or {})
                decision = mapped or {"action": "reply", "reply": raw_text or "Please repeat that.", "params": {}}
                print(f"[ROUTER toolUse] {tool_use.get('name')}({tool_use.get('input')}) -> {decision['action']} {decision.get('params')}")
            else:
                decision = _parse_router_json(raw_text)
                print(f"[ROUTER text] {decision['action']} -> {decision.get('reply', '')[:80]}")
        else:
            raw_router = await self._openai_completion(
                model=self.router_model,
                system_prompt=self._build_openai_router_prompt(lang, now_str, has_camera, ctx),
                history=history,
                user_text=clean_q,
                image_base64=None,
                temperature=0.1,
            )
            decision = _parse_router_json(raw_router)

        action = decision["action"]
        params = decision.get("params") or {}

        if action == "need_camera":
            if not has_camera:
                return {
                    "action": "reply",
                    "reply": "Your camera is off right now.",
                    "usedCamera": False,
                    "safetyFiltered": False,
                    "params": {},
                }
            return {
                "action": "need_camera",
                "reason": decision.get("reason") or "Visual check needed",
                "reply": "",
                "usedCamera": False,
                "safetyFiltered": False,
                "params": {},
            }

        if action == "control" and params.get("type") == "repeat":
            last_assistant = next(
                (m["content"] for m in reversed(history) if m.get("role") == "assistant"),
                "Nothing to repeat yet.",
            )
            return {
                "action": "control",
                "reply": last_assistant,
                "usedCamera": False,
                "safetyFiltered": False,
                "params": params,
            }

        reply_text = decision.get("reply") or ""
        safe_reply, filtered = apply_safety_filter(reply_text, lang) if reply_text else ("", False)
        return {
            "action": action,
            "reply": safe_reply,
            "usedCamera": False,
            "safetyFiltered": filtered,
            "params": params,
            **({"unrecognized": True} if decision.get("unrecognized") else {}),
        }
