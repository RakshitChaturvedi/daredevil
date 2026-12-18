"""AWS Speech adapters: Amazon Transcribe Streaming (STT) and Amazon Polly Neural (TTS)."""

from __future__ import annotations

import asyncio
import html
import json
import os
from functools import lru_cache
from typing import Optional

POLLY_SUPPORTED_LANGS = {"en-IN", "hi-IN"}
TRANSCRIBE_STREAMING_LANGS = {"en-IN", "hi-IN"}
LOCAL_STT_LANGS = {"en-IN"}

_POLLY_CLIENT = None


def get_speech_config() -> dict[str, object]:
    return {
        "sttProvider": os.environ.get("STT_PROVIDER", "browser").strip().lower(),
        "ttsProvider": os.environ.get("TTS_PROVIDER", "browser").strip().lower(),
        "awsRegion": os.environ.get("AWS_REGION", "ap-south-1").strip(),
        "pollyVoiceId": os.environ.get("POLLY_VOICE_ID", "Kajal").strip(),
        "pollyEngine": os.environ.get("POLLY_ENGINE", "neural").strip(),
        "transcribeStreamingLangs": sorted(TRANSCRIBE_STREAMING_LANGS),
        "localSttLangs": sorted(LOCAL_STT_LANGS) if os.environ.get("VOSK_MODEL_PATH") else [],
        "pollyLangs": sorted(POLLY_SUPPORTED_LANGS),
    }


@lru_cache(maxsize=1)
def _get_vosk_model(model_path: str):
    from vosk import Model

    return Model(model_path=model_path)


def transcribe_pcm_locally(pcm_bytes: bytes, sample_rate_hz: int) -> str:
    from vosk import KaldiRecognizer

    recognizer = KaldiRecognizer(_get_vosk_model(os.environ["VOSK_MODEL_PATH"]), sample_rate_hz)
    segments = []
    for offset in range(0, len(pcm_bytes), 8000):
        if recognizer.AcceptWaveform(pcm_bytes[offset : offset + 8000]):
            segments.append(json.loads(recognizer.Result())["text"])
    segments.append(json.loads(recognizer.FinalResult())["text"])
    return " ".join(segment for segment in segments if segment)


async def transcribe_pcm_with_aws(
    pcm_bytes: bytes,
    lang: str = "en-IN",
    sample_rate_hz: int = 16000,
) -> tuple[str, Optional[str]]:
    """Stream 16-bit mono PCM utterance to Amazon Transcribe Streaming.

    Returns (transcript, fallback_reason).
    """
    if not pcm_bytes:
        return "", None
    if lang not in TRANSCRIBE_STREAMING_LANGS:
        return "", f"Transcribe streaming fallback for {lang}"

    from amazon_transcribe.client import TranscribeStreamingClient
    from amazon_transcribe.handlers import TranscriptResultStreamHandler
    from amazon_transcribe.model import TranscriptEvent

    region = os.environ.get("AWS_REGION", "ap-south-1").strip()
    finals: list[str] = []
    last_partial: list[str] = []

    class CollectorHandler(TranscriptResultStreamHandler):
        async def handle_transcript_event(self, transcript_event: TranscriptEvent) -> None:
            for result in transcript_event.transcript.results:
                if not result.alternatives:
                    continue
                transcript = result.alternatives[0].transcript.strip()
                if not transcript:
                    continue
                if not result.is_partial:
                    finals.append(transcript)
                    last_partial.clear()
                else:
                    last_partial[:] = [transcript]

    import boto3
    from amazon_transcribe.auth import StaticCredentialResolver

    # Use the same refreshable AWS profile as Bedrock and Polly for each stream.
    def resolve_credentials():
        credentials = boto3.Session().get_credentials()
        if credentials is None:
            raise RuntimeError("AWS credentials unavailable")
        keys = credentials.get_frozen_credentials()
        return StaticCredentialResolver(keys.access_key, keys.secret_key, keys.token)

    client = TranscribeStreamingClient(
        region=region, credential_resolver=await asyncio.to_thread(resolve_credentials)
    )
    stream = await client.start_stream_transcription(
        language_code=lang,
        media_sample_rate_hz=sample_rate_hz,
        media_encoding="pcm",
    )

    async def write_chunks() -> None:
        chunk_size = 8192
        for i in range(0, len(pcm_bytes), chunk_size):
            await stream.input_stream.send_audio_event(audio_chunk=pcm_bytes[i : i + chunk_size])
        await stream.input_stream.end_stream()

    handler = CollectorHandler(stream.output_stream)
    await asyncio.gather(write_chunks(), handler.handle_events())

    text = " ".join(finals).strip() if finals else " ".join(last_partial).strip()
    return text, None


def _get_polly_client(region: str):
    global _POLLY_CLIENT
    if _POLLY_CLIENT is None:
        import boto3

        _POLLY_CLIENT = boto3.client("polly", region_name=region)
    return _POLLY_CLIENT


def synthesize_with_polly(
    text: str,
    lang: str = "en-IN",
    rate: float = 1.0,
) -> tuple[Optional[bytes], Optional[str]]:
    """Synthesize MP3 audio via Amazon Polly with SSML speaking-rate support."""
    if lang not in POLLY_SUPPORTED_LANGS:
        return None, f"Amazon Polly does not offer a voice for {lang}; using browser TTS."

    cfg = get_speech_config()
    polly = _get_polly_client(str(cfg["awsRegion"]))

    rate_pct = max(70, min(140, int(round(rate * 100))))
    escaped = html.escape(text)
    ssml = f'<speak><prosody rate="{rate_pct}%">{escaped}</prosody></speak>'

    resp = polly.synthesize_speech(
        Text=ssml,
        TextType="ssml",
        OutputFormat="mp3",
        VoiceId=str(cfg["pollyVoiceId"]),
        Engine=str(cfg["pollyEngine"]),
        LanguageCode=lang,
    )
    audio_stream = resp.get("AudioStream")
    if audio_stream is None:
        return None, "Polly returned no audio stream."
    return audio_stream.read(), None
