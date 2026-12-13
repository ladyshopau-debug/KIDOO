"""Groq calls: speech-to-text and JSON chat. Kept tiny so it is easy to swap providers later."""
import json
import logging
import time
from groq import Groq
from . import config

log = logging.getLogger("kidoo")
_client = None


def client() -> Groq:
    global _client
    if _client is None:
        _client = Groq(api_key=config.GROQ_API_KEY)
    return _client


def transcribe(audio: bytes, filename: str = "speech.webm", prompt: str = "") -> str:
    """Audio is sent to Groq and never written to disk here.

    prompt: a little context (names, topic words) so Whisper spells them right ("dinosaurs", not "dissenters").
    If Groq rejects the prompt, try once more without it.
    """
    kw = dict(file=(filename, audio), model=config.STT_MODEL, language="en", temperature=0.0)
    if prompt:
        try:
            return (client().audio.transcriptions.create(prompt=prompt[:400], **kw).text or "").strip()
        except Exception as e:  # noqa: BLE001
            log.warning("transcribe with prompt failed (%s), retrying without", type(e).__name__)
    return (client().audio.transcriptions.create(**kw).text or "").strip()


def _call(model: str, system: str, user: str, temperature: float) -> dict:
    kwargs = dict(
        model=model,
        messages=[{"role": "system", "content": system}, {"role": "user", "content": user}],
        temperature=temperature,
        response_format={"type": "json_object"},
        max_tokens=900,
    )
    if "gpt-oss" in model:
        kwargs["reasoning_effort"] = "low"   # reasoning model: keep thinking short so replies stay quick
    r = client().chat.completions.create(**kwargs)
    return json.loads(r.choices[0].message.content or "{}")


def chat_json(system: str, user: str, temperature: float = 0.6, **_) -> dict:
    """Main model, one short retry if Groq says 'too many requests', then the backup model."""
    last_err = None
    for m in [config.CHAT_MODEL, config.BACKUP_MODEL]:
        for attempt in (1, 2):
            try:
                out = _call(m, system, user, temperature)
                if isinstance(out, dict):
                    out["_model"] = m
                return out
            except Exception as e:   # rate limit, retired model, bad JSON...
                last_err = e
                name = type(e).__name__
                log.warning("model %s failed (try %d): %s", m, attempt, name)
                if "RateLimit" in name and attempt == 1:
                    time.sleep(1.5)
                    continue
                break
    raise last_err


MODEL_STATUS: dict = {"checked": False, "missing": []}


def check_models():
    """At startup: make sure the configured models exist for this Groq account (logs + setup-screen warning)."""
    try:
        available = {m.id for m in client().models.list().data}
    except Exception as e:
        MODEL_STATUS.update(checked=True, missing=[], error=f"could not list models: {type(e).__name__}")
        log.warning("model check failed: %s", type(e).__name__)
        return
    missing = [m for m in (config.CHAT_MODEL, config.BACKUP_MODEL, config.STT_MODEL) if m not in available]
    MODEL_STATUS.update(checked=True, missing=missing, error=None)
    if missing:
        log.error("MODELS NOT AVAILABLE on this Groq account: %s", ", ".join(missing))
    else:
        log.info("models OK: %s, %s, %s", config.CHAT_MODEL, config.BACKUP_MODEL, config.STT_MODEL)
