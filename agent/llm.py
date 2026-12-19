"""LLM factory (Gemini primary, Groq fallback) and small async/text helpers."""
from __future__ import annotations

import asyncio
import logging
import os
from concurrent.futures import ThreadPoolExecutor
from typing import Any, Sequence

from dotenv import load_dotenv

load_dotenv()
log = logging.getLogger(__name__)

GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-2.5-flash")
GROQ_MODEL = os.getenv("GROQ_MODEL", "llama-3.3-70b-versatile")

_model_cache: dict[str, Any] = {}


def _base_models() -> list[Any]:
    """Instantiate available chat models in priority order: Gemini, then Groq."""
    models: list[Any] = []
    gemini_key = os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY")
    groq_key = os.getenv("GROQ_API_KEY")

    if gemini_key:
        if "gemini" not in _model_cache:
            from langchain_google_genai import ChatGoogleGenerativeAI

            _model_cache["gemini"] = ChatGoogleGenerativeAI(
                model=GEMINI_MODEL, google_api_key=gemini_key, temperature=0, max_retries=1
            )
        models.append(_model_cache["gemini"])
    if groq_key:
        if "groq" not in _model_cache:
            from langchain_groq import ChatGroq

            _model_cache["groq"] = ChatGroq(
                model=GROQ_MODEL, api_key=groq_key, temperature=0, max_retries=1
            )
        models.append(_model_cache["groq"])
    return models


def llm_available() -> dict[str, bool]:
    return {
        "gemini": bool(os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY")),
        "groq": bool(os.getenv("GROQ_API_KEY")),
    }


def build_llm(tools: Sequence[Any] | None = None):
    """Return a chat model (optionally tool-bound). Gemini falls back to Groq on any error
    (rate limit, quota, outage); if the Gemini key is missing, Groq is used directly."""
    models = _base_models()
    if not models:
        raise RuntimeError("No LLM configured: set GEMINI_API_KEY and/or GROQ_API_KEY in .env")
    if tools:
        models = [m.bind_tools(list(tools)) for m in models]
    primary, *fallbacks = models
    return primary.with_fallbacks(fallbacks) if fallbacks else primary


def text_of(content: Any) -> str:
    """Normalise LangChain message content (str or list of parts) into plain text."""
    if content is None:
        return ""
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts: list[str] = []
        for part in content:
            if isinstance(part, str):
                parts.append(part)
            elif isinstance(part, dict) and part.get("type", "text") == "text":
                parts.append(str(part.get("text", "")))
        return "".join(parts)
    return str(content)


def classify(system_prompt: str, user_text: str, labels: Sequence[str]) -> str | None:
    """Ask the LLM to answer with exactly one of `labels`. Returns None if no LLM is
    reachable or the answer is unparseable (callers decide fail-open vs fail-closed)."""
    from langchain_core.messages import HumanMessage, SystemMessage

    try:
        llm = build_llm()
        reply = llm.invoke([SystemMessage(content=system_prompt), HumanMessage(content=user_text)])
        answer = text_of(reply.content).upper()
        positions = [(answer.find(label), label) for label in labels if label in answer]
        return min(positions)[1] if positions else None
    except Exception as exc:  # noqa: BLE001
        log.warning("LLM classification unavailable: %s", exc)
        return None


def run_sync(coro):
    """Run a coroutine from sync code, even if an event loop is already running."""
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return asyncio.run(coro)
    with ThreadPoolExecutor(max_workers=1) as pool:
        return pool.submit(asyncio.run, coro).result()
