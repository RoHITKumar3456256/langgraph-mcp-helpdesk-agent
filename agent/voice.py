"""Voice pipeline: Groq Whisper (STT) -> run_agent (same guardrails as text) -> edge-tts (TTS)."""
from __future__ import annotations

import asyncio
import logging
import os
import re

from agent.graph import run_agent
from agent.guardrails import redact_pii
from agent.llm import run_sync

log = logging.getLogger(__name__)

STT_MODEL = "whisper-large-v3-turbo"
TTS_VOICE = os.getenv("TTS_VOICE", "en-IN-NeerjaNeural")
TTS_FALLBACK_VOICE = "en-US-AriaNeural"
MAX_SPOKEN_SENTENCES = 3
MAX_SPOKEN_CHARS = 450


def transcribe_audio(audio_bytes: bytes) -> str:
    """Speech-to-text with Groq Whisper (whisper-large-v3-turbo)."""
    api_key = os.getenv("GROQ_API_KEY")
    if not api_key:
        raise RuntimeError("GROQ_API_KEY is required for speech-to-text (voice tab).")
    if not audio_bytes:
        raise ValueError("Empty audio recording.")
    from groq import Groq

    client = Groq(api_key=api_key)
    response = client.audio.transcriptions.create(
        file=("question.wav", audio_bytes),
        model=STT_MODEL,
        response_format="text",
        language=os.getenv("WHISPER_LANGUAGE", "en"),
        temperature=0.0,
    )
    text = response if isinstance(response, str) else getattr(response, "text", "")
    return (text or "").strip()


def to_spoken_text(answer: str) -> str:
    """Make a redacted answer TTS-friendly: strip markdown and citations, keep 2-3 sentences."""
    text = redact_pii(answer)
    text = re.sub(r"\[REDACTED_([A-Z]+)\]", r"\1 redacted", text)  # speakable words, not tokens
    text = re.sub(r"\(?\s*Sources?:[^)\n]*\)?", " ", text, flags=re.I)       # citations stay on screen
    text = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", text)                        # [label](url) -> label
    text = re.sub(r"[`*_#>]+", "", text)
    text = re.sub(r"^\s*[-\u2022]\s+", "", text, flags=re.M)
    text = re.sub(r"\s+", " ", text).strip()
    sentences = re.split(r"(?<=[.!?])\s+", text)
    spoken = " ".join(sentences[:MAX_SPOKEN_SENTENCES]).strip()
    if len(spoken) > MAX_SPOKEN_CHARS:
        spoken = spoken[:MAX_SPOKEN_CHARS].rsplit(" ", 1)[0].rstrip(",;:") + "."
    return redact_pii(spoken)


async def _synthesize(text: str, voice: str) -> bytes:
    import edge_tts

    audio = bytearray()
    async for chunk in edge_tts.Communicate(text, voice).stream():
        if chunk["type"] == "audio":
            audio.extend(chunk["data"])
    return bytes(audio)


def synthesize_speech(text: str) -> bytes:
    """Text-to-speech with edge-tts (free, no key). Returns MP3 bytes."""
    text = (text or "").strip()
    if not text:
        raise ValueError("Nothing to synthesize.")
    last_error: Exception | None = None
    for voice in (TTS_VOICE, TTS_FALLBACK_VOICE):
        try:
            audio = run_sync(_synthesize(text, voice))
            if audio:
                return audio
        except Exception as exc:  # noqa: BLE001
            last_error = exc
            log.warning("TTS voice %s failed: %s", voice, exc)
    raise RuntimeError(f"Text-to-speech failed: {last_error}")


def handle_transcript(transcript: str, history: list[dict] | None = None) -> dict:
    """Every spoken transcript enters the SAME run_agent() used by the text chat, so the
    input/output guardrails are identical for both channels."""
    result = run_agent(transcript, history)
    result["transcript"] = transcript
    result["spoken_text"] = to_spoken_text(result["answer"])
    return result


def handle_voice_audio(audio_bytes: bytes) -> dict:
    """Full voice turn: audio -> transcript -> run_agent -> concise spoken answer -> audio."""
    transcript = transcribe_audio(audio_bytes)
    if not transcript:
        raise ValueError("I couldn't hear anything in that recording. Please try again.")
    result = handle_transcript(transcript)
    result["audio"] = synthesize_speech(result["spoken_text"])
    return result
