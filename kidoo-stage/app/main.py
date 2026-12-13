"""Kidoo Stage — web server. Run: uvicorn app.main:app --host 0.0.0.0 --port 7860"""
import asyncio
import hmac
import logging
import time
import uuid
from pathlib import Path

from fastapi import FastAPI, File, Form, Header, HTTPException, UploadFile
from fastapi.concurrency import run_in_threadpool
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from . import config, engine, tts
from . import llm

logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
log = logging.getLogger("kidoo")
app = FastAPI(title="Kidoo Stage", docs_url=None, redoc_url=None)
SESSIONS: dict = {}          # in memory only — gone when the session ends or the Space restarts
MAX_AUDIO_BYTES = 2_000_000  # ~1 minute of compressed speech


def check_password(pw: str | None):
    if not config.APP_PASSWORD:
        raise HTTPException(503, "APP_PASSWORD is not set on the server.")
    if not pw or not hmac.compare_digest(pw, config.APP_PASSWORD):
        raise HTTPException(401, "Wrong password")


def cleanup():
    cutoff = time.time() - 60 * 60
    for sid in [k for k, s in SESSIONS.items() if s.started < cutoff]:
        SESSIONS.pop(sid, None)
    for sid in [k for k, (t, _) in FINISHED.items() if t < time.time() - 120]:
        FINISHED.pop(sid, None)


# Voice cache: fixed lines (welcome, "Your turn!", little sounds) are made once and reused instantly.
_VOICE_CACHE: dict = {}


async def voice(text: str, speaker: str, age: int, gender: str):
    key = (text, speaker, 5 if age <= 5 else 7, gender)
    if key in _VOICE_CACHE:
        return _VOICE_CACHE[key]
    try:
        audio = await tts.speak(text, speaker, age, gender)
    except Exception:
        return None  # the app still shows the text
    if len(_VOICE_CACHE) > 400:
        _VOICE_CACHE.clear()
    _VOICE_CACHE[key] = audio
    return audio


async def with_audio(lines: list, age: int = 7, gender: str = "girl") -> list:
    async def one(l):
        l["audio"] = await voice(l["text"], l["speaker"], age, gender)
        return l
    return list(await asyncio.gather(*(one(l) for l in lines)))


FILLERS = [("Ooh!", "pip"), ("Okay!", "teacher"), ("Oh, nice!", "teacher"), ("Hmm!", "pip")]


async def cues_for(s, name: str | None = None) -> dict:
    """Short ready-made sounds the phone can play with no waiting."""
    if name:
        return {"your_turn": await voice(f"Your turn, {name}!", "teacher", s.age, s.gender)}
    turn, *fill = await asyncio.gather(voice("Your turn!", "teacher", s.age, s.gender),
                                       *(voice(t, sp, s.age, s.gender) for t, sp in FILLERS))
    return {"your_turn": turn,
            "fillers": [{"speaker": sp, "audio": a} for (t, sp), a in zip(FILLERS, fill) if a]}


async def respond(s, heard: str, stt_ms: int = 0) -> dict:
    """Run one turn and measure each step (shown to the parent at the end).

    Speed: only the FIRST line's voice is made before replying. The phone plays it right away and fetches the
    other lines' voices (/api/voice) while it plays.
    """
    if not heard:
        s.stt_empty += 1
    t0 = time.perf_counter()
    lines = await run_in_threadpool(engine.handle_turn, s, heard)
    t1 = time.perf_counter()
    first, rest = lines[:1], lines[1:]
    jobs = [with_audio(first, s.age, s.gender)]
    want_name_cue = bool(s.kid_name and not s.name_cue_sent and not s.ended)
    if want_name_cue:
        s.name_cue_sent = True
        jobs.append(cues_for(s, s.kid_name))
    results = await asyncio.gather(*jobs)
    t2 = time.perf_counter()
    for l in rest:
        vid = uuid.uuid4().hex[:12]
        s.pending_voice[vid] = (l["text"], l["speaker"])
        l["audio"] = None
        l["voice_id"] = vid
    timing = {"stt_ms": stt_ms, "ai_ms": int((t1 - t0) * 1000), "voice_ms": int((t2 - t1) * 1000)}
    s.timings.append(timing)
    out = payload(s, results[0] + rest, heard)
    out["timing"] = timing
    if want_name_cue:
        out["cues"] = results[1]
    if s.ended:
        SESSIONS.pop(s.id, None)
        FINISHED[s.id] = (time.time(), s)      # keep briefly so the last voices can still be fetched
    return out


FINISHED: dict = {}


class VoiceReq(BaseModel):
    session_id: str
    voice_id: str


@app.post("/api/voice")
async def get_voice(req: VoiceReq, x_app_password: str | None = Header(None)):
    """The voice for a line that was sent without audio (made while the first line is playing)."""
    check_password(x_app_password)
    s = SESSIONS.get(req.session_id) or (FINISHED.get(req.session_id) or (0, None))[1]
    if not s or req.voice_id not in s.pending_voice:
        raise HTTPException(404, "Unknown line")
    text, speaker = s.pending_voice.pop(req.voice_id)
    return {"audio": await voice(text, speaker, s.age, s.gender)}


class ChoiceReq(BaseModel):
    session_id: str
    choice: str


@app.post("/api/choice")
async def choice(req: ChoiceReq, x_app_password: str | None = Header(None)):
    """The 👍 / 🛑 buttons when Miss Lily asks 'keep going or enough for today?'."""
    check_password(x_app_password)
    s = SESSIONS.get(req.session_id)
    if not s:
        raise HTTPException(404, "Session expired. Please start again.")
    return await respond(s, "keep going" if req.choice == "continue" else "enough for today")


def payload(s, lines, heard=None):
    out = {"session_id": s.id, "lines": lines, "heard": heard, "ended": s.ended,
           "phase": s.phase_key, "gender": s.gender, "choices": s.phase_key == "checkin" and not s.ended,
           "seconds_left": max(0, int(s.minutes * 60 - (time.time() - s.started)))}
    if s.ended:
        out["summary"] = engine.parent_summary(s)
    return out


class StartReq(BaseModel):
    age: int
    minutes: int = 20
    gender: str = "girl"
    history: list = []          # numbers from earlier sessions, kept only on the phone
    hour: int | None = None     # the phone's local hour → the right greeting


@app.post("/api/check")
def check(x_app_password: str | None = Header(None)):
    check_password(x_app_password)
    return {"ok": True}


@app.post("/api/start")
async def start(req: StartReq, x_app_password: str | None = Header(None)):
    check_password(x_app_password)
    cleanup()
    s, lines = engine.new_session(req.age, req.minutes, req.gender, req.history, req.hour)
    SESSIONS[s.id] = s
    lines, cues = await asyncio.gather(with_audio(lines, s.age, s.gender), cues_for(s))
    out = payload(s, lines)
    out["cues"] = cues
    return out


@app.post("/api/turn")
async def turn(session_id: str = Form(...), audio: UploadFile = File(...),
               x_app_password: str | None = Header(None)):
    check_password(x_app_password)
    s = SESSIONS.get(session_id)
    if not s:
        raise HTTPException(404, "Session expired. Please start again.")
    data = await audio.read()
    if len(data) > MAX_AUDIO_BYTES:
        raise HTTPException(413, "Recording too long")
    t0 = time.perf_counter()
    try:
        heard = await run_in_threadpool(llm.transcribe, data, audio.filename or "speech.webm", engine.stt_hint(s))
    except Exception:
        heard = ""
    finally:
        del data  # audio is never stored
    return await respond(s, heard, int((time.perf_counter() - t0) * 1000))


class TextTurn(BaseModel):
    session_id: str
    text: str


@app.on_event("startup")
async def startup_check():
    if config.GROQ_API_KEY:
        await run_in_threadpool(llm.check_models)


@app.get("/api/config")
def get_config():
    warnings = []
    if not config.GROQ_API_KEY:
        warnings.append("GROQ_API_KEY is not set on the server.")
    if llm.MODEL_STATUS.get("missing"):
        warnings.append("AI model not available: " + ", ".join(llm.MODEL_STATUS["missing"]) + ". Change it in Render → Environment.")
    return {"text_test_mode": config.TEXT_TEST_MODE, "warnings": warnings}


class ClientLog(BaseModel):
    message: str
    session_id: str | None = None


@app.post("/api/client_log")
def client_log(req: ClientLog, x_app_password: str | None = Header(None)):
    """Errors from the phone (no child words), so they show up in Render's logs."""
    check_password(x_app_password)
    log.warning("client error: %s", req.message[:300])
    s = SESSIONS.get(req.session_id or "")
    if s:
        s.errors.append("phone: " + req.message[:200])
    return {"ok": True}


@app.post("/api/turn_text")
async def turn_text(req: TextTurn, x_app_password: str | None = Header(None)):
    """Grown-up test mode: type instead of talking (same cage, same flow)."""
    check_password(x_app_password)
    if not config.TEXT_TEST_MODE:
        raise HTTPException(403, "Text test mode is off")
    s = SESSIONS.get(req.session_id)
    if not s:
        raise HTTPException(404, "Session expired. Please start again.")
    return await respond(s, req.text.strip()[:500])


@app.post("/api/end")
def end(session_id: str = Form(...), x_app_password: str | None = Header(None)):
    """Grown-up exit. Returns the conversation so far for the parent screen, then forgets it."""
    check_password(x_app_password)
    s = SESSIONS.pop(session_id, None)
    if not s:
        return {"ok": True}
    s.end_reason = s.end_reason or "stopped"
    return {"ok": True, "summary": engine.parent_summary(s)}


@app.middleware("http")
async def no_stale_files(request, call_next):
    # Always check for a newer index.html / app.js, so phones never mix old and new files.
    resp = await call_next(request)
    if not request.url.path.startswith("/api/"):
        resp.headers["Cache-Control"] = "no-cache"
    return resp


app.mount("/", StaticFiles(directory=Path(__file__).parent.parent / "static", html=True), name="static")
