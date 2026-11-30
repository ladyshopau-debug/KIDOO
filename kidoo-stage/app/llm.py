"""Groq calls: speech-to-text and JSON chat. Kept tiny so it is easy to swap providers later."""
import json
from groq import Groq
from . import config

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


def chat_json(system: str, user: str, temperature: float = 0.6) -> dict:
    r = client().chat.completions.create(
        model=config.CHAT_MODEL,
        messages=[{"role": "system", "content": system}, {"role": "user", "content": user}],
        temperature=temperature,
        max_tokens=200,
        response_format={"type": "json_object"},
    )
    try:
        return json.loads(r.choices[0].message.content)
    except (json.JSONDecodeError, TypeError, IndexError):
        return {}
