"""Groq calls: speech-to-text and JSON chat. Kept tiny so it is easy to swap providers later."""
import json
import logging
from groq import Groq
from . import config

log = logging.getLogger("kidoo")
_client = None


def client() -> Groq:
    global _client
    if _client is None:
        _client = Groq(api_key=config.GROQ_API_KEY)
    return _client


def transcribe(audio: bytes, filename: str = "speech.webm") -> str:
    """Audio is sent to Groq and never written to disk here."""
    r = client().audio.transcriptions.create(
        file=(filename, audio), model=config.STT_MODEL, language="en", temperature=0.0,
    )
    return (r.text or "").strip()


def _call(model: str, system: str, user: str, temperature: float, fast: bool) -> dict:
    kwargs = dict(
        model=model,
        messages=[{"role": "system", "content": system}, {"role": "user", "content": user}],
        temperature=temperature,
        response_format={"type": "json_object"},
        max_tokens=600,
    )
    if "gpt-oss" in model:
        # reasoning model: keep thinking short so replies stay quick
        kwargs["reasoning_effort"] = "low"
    r = client().chat.completions.create(**kwargs)
    return json.loads(r.choices[0].message.content or "{}")


def chat_json(system: str, user: str, temperature: float = 0.6, fast: bool = False) -> dict:
    """fast=True uses the small quick model (for the safety classifier)."""
    models = [config.FAST_MODEL] if fast else [config.CHAT_MODEL, config.BACKUP_MODEL]
    last_err = None
    for m in models:
        try:
            out = _call(m, system, user, temperature, fast)
            if isinstance(out, dict):
                out["_model"] = m
            return out
        except Exception as e:  # rate limit, retired model, bad JSON...
            last_err = e
            log.warning("model %s failed: %s", m, type(e).__name__)
    raise last_err
