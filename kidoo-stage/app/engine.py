"""One turn of the session: child's words in → list of lines to speak out.

Pure logic (no web, no audio) so it can be tested without network.
"""
import logging
import re
import time
import uuid
from concurrent.futures import ThreadPoolExecutor

from . import safety
from . import llm as llm_module
from .scenario import (COACH, FRIEND, FALLBACK, REDIRECT_LINE, UNSAFE_LINE, DISTRESS_LINE, RETRY_LINE,
                       CLOSING_LINE, OPENING, PHASE_OPENERS, PICTURES, CORRECTION_GAP, WRAP_WARNING_SECONDS,
                       TOPICS, SKILL_KEYS, talk_goal,
                       Session, min_turns, max_turns, line_words, system_prompt, turn_prompt,
                       pip_question_prompt, wrapup_prompt)

llm = llm_module  # replaced by a fake in tests
log = logging.getLogger("kidoo")
_pool = ThreadPoolExecutor(max_workers=8)
WHO = {"teacher": COACH, "miss lily": COACH, "lily": COACH, "pip": FRIEND}
BYE = re.compile(r"\b(bye|goodbye|good bye|see you|see ya|cya|ciao)\b", re.I)


def line(speaker, text, event=None, picture=None):
    return {"speaker": speaker, "text": text, "event": event, "picture": picture}


def _say(s: Session, speaker: str, text: str, event=None, picture=None):
    s.transcript.append((speaker, text))
    return line(speaker, text, event, picture)


def _names(s: Session) -> dict:
    return {"name_comma": f"{s.kid_name}, " if s.kid_name else "",
            "name_space": f" {s.kid_name}" if s.kid_name else "",
            "name_or_them": s.kid_name or "them",
            "topic": s.topic or "something you love",
            "goal": talk_goal(s),
            "pip_question": s.pip_question}


def _opener(s: Session, key: str) -> list:
    out = []
    for sp, txt in PHASE_OPENERS[key]:
        t = txt.format(**_names(s))
        out.append(_say(s, sp, t[0].upper() + t[1:]))
    return out


def _go(s: Session, phase_key: str):
    s.phase_key = phase_key
    s.turns_in_phase = 0


def new_session(age: int, minutes: int = 15, gender: str = "girl") -> tuple[Session, list]:
    age = 5 if age <= 5 else 7
    minutes = max(5, min(30, int(minutes or 15)))
    gender = "boy" if str(gender).lower() == "boy" else "girl"
    s = Session(id=uuid.uuid4().hex, age=age, started=time.time(), minutes=minutes, gender=gender)
    return s, [_say(s, sp, t) for sp, t in OPENING]


def _end(s: Session, reason: str):
    s.ended = True
    s.end_reason = reason


def _clean_topic(raw):
    if not raw or str(raw).lower() in ("null", "none"):
        return None
    words = re.sub(r"[^A-Za-z0-9.' -]", " ", str(raw)).split()
    return " ".join(words[:4]) or None


def _clean_name(raw):
    if not raw or str(raw).lower() in ("null", "none", "unknown", "kid"):
        return None
    w = re.sub(r"[^A-Za-z'-]", "", str(raw).split()[0])
    return w[:15].capitalize() if len(w) >= 2 else None


def _track(s: Session, r):
    m = r.get("_model", "none (backup lines)") if isinstance(r, dict) and r else "none (backup lines)"
    s.models[m] = s.models.get(m, 0) + 1


def _ask(s: Session, system: str, user: str, temperature=0.7) -> dict:
    try:
        r = llm.chat_json(system, user, temperature=temperature)
    except Exception:
        r = {}
    r = r if isinstance(r, dict) else {}
    _track(s, r)
    return r


def _classify(s: Session, text: str) -> str:
    try:
        r = llm.chat_json(safety.CLASSIFIER_PROMPT.format(age=s.age, stage_goal=s.phase.goal),
                          f'Child said: "{text}"', temperature=0.0, fast=True)
        cat = r.get("category", "on_task")
        return cat if cat in {"on_task", "off_topic", "unsafe", "distress"} else "on_task"
    except Exception:
        return "on_task"


def _lines_from(s: Session, r: dict, picture=None) -> list:
    out = []
    for item in (r.get("lines") or [])[:2]:
        if not isinstance(item, dict):
            continue
        speaker = WHO.get(str(item.get("who", "")).strip().lower())
        if not speaker:
            continue
        safe, reason = safety.check_output(str(item.get("say") or ""), s.age, line_words(s.age) + 6)
        if safe:
            out.append(_say(s, speaker, safe, picture=picture if not out else None))
        else:
            log.info("line replaced: phase=%s reason=%s", s.phase_key, reason)
    return out


def _picture(s: Session, r: dict):
    key = str(r.get("picture") or "").strip().lower()
    if key in PICTURES and key != s.last_picture:
        s.last_picture = key
        emoji, label = PICTURES[key]
        return {"emoji": emoji, "label": label}
    return None


QUESTION_START = re.compile(r"^(what|why|how|where|when|who|which|do|does|did|can|could|are|is|have|has|will|would|wanna|want)\b", re.I)
GREETING = re.compile(r"\b(hi|hello|hey|g'?day|good morning|my name is|i'?m [a-z]+)\b", re.I)


def _count_skills(s: Session, text: str, r: dict):
    if s.phase_key in ("stage", "goodbye"):
        return
    found = {k for k in (r.get("kid_skills") or []) if isinstance(k, str) and k in SKILL_KEYS}
    t = text.strip()
    if "?" in t or (QUESTION_START.match(t) and len(t.split()) >= 3):
        found.add("asked_question")
    if len(t.split()) >= 5:
        found.add("full_answer")
    if GREETING.search(t) and s.total_turns <= 2:
        found.add("started_conversation")
    for k in found:
        s.skills[k] += 1


def _wrapup(s: Session, lead_in: list | None = None) -> list:
    """Feedback + mission from Miss Lily, then Pip says bye. The session ends when the kid says bye."""
    out = list(lead_in or [])
    r = _ask(s, system_prompt(s), wrapup_prompt(s))
    fb, _ = safety.check_output(str(r.get("say") or ""), s.age, 60)
    out.append(_say(s, COACH, fb or "You worked really hard today. This week, try saying hi to someone and asking them a question!"))
    s.mission = str(r.get("mission") or f"Say hi to someone and tell them about {s.topic or 'something you love'}.")[:160]
    s.home_tip = str(r.get("home_tip") or "Ask your child one question about their day, then let them ask you one back.")[:200]
    s.wrapping_up = True
    out += _opener(s, "sticker")
    out[-1]["event"] = "sticker"
    _go(s, "goodbye")
    return out + _opener(s, "goodbye")


def handle_turn(s: Session, child_text: str) -> list:
    if s.ended:
        return []
    elapsed = time.time() - s.started
    limit = s.minutes * 60

    if elapsed > limit + 180:            # hard stop, even mid-goodbye
        _end(s, "time_up")
        return [_say(s, COACH, CLOSING_LINE.format(**_names(s)), event="end")]

    text = (child_text or "").strip()
    if safety.is_empty_or_noise(text):
        return [line(COACH, RETRY_LINE)]

    s.transcript.append(("child", text))
    s.turns_in_phase += 1
    s.total_turns += 1
    k = s.phase_key

    if safety.is_distress(text):
        _end(s, "parent_needed")
        return [_say(s, COACH, DISTRESS_LINE, event="parent_needed")]

    if k == "goodbye" and BYE.search(text):
        _end(s, "finished")
        return [_say(s, COACH, CLOSING_LINE.format(**_names(s)), event="end")]

    correction_ok = (k in ("meet", "chat", "plan", "checkin")
                     and s.total_turns - s.last_correction_turn >= CORRECTION_GAP)
    f_cat = _pool.submit(_classify, s, text)
    f_reply = _pool.submit(_ask, s, system_prompt(s), turn_prompt(s, correction_ok), 0.8)
    cat = f_cat.result()
    log.info("turn: phase=%s turn=%d category=%s", k, s.turns_in_phase, cat)

    if cat == "distress":
        _end(s, "parent_needed")
        return [_say(s, COACH, DISTRESS_LINE, event="parent_needed")]

    r = f_reply.result()
    if cat in ("off_topic", "unsafe"):
        out = [_say(s, COACH, REDIRECT_LINE if cat == "off_topic" else UNSAFE_LINE)]
    else:
        s.kid_name = s.kid_name or _clean_name(r.get("kid_name"))
        if k in ("meet", "chat") and not s.topic:
            s.topic = _clean_topic(r.get("topic"))
        if r.get("corrected") and correction_ok:
            s.last_correction_turn = s.total_turns
        _count_skills(s, text, r)
        out = _lines_from(s, r, _picture(s, r)) or [_say(s, *FALLBACK)]

    # Time: a warning near the end, then a warm wrap-up (never a sudden cut).
    if not s.wrapping_up and k not in ("goodbye",):
        if elapsed > limit:
            return _wrapup(s, out + [_say(s, COACH, "Oh, look at the time! That's all for today.")])
        if elapsed > limit - WRAP_WARNING_SECONDS and k in ("meet", "chat") and not s.warned:
            s.warned = True
            out += _opener(s, "time_warning")

    if cat in ("off_topic", "unsafe"):
        if s.turns_in_phase < max_turns(s):
            return out
        r = {}   # stuck off-topic too long: move on below

    done = bool(r.get("phase_done")) and s.turns_in_phase >= min_turns(s)
    at_cap = s.turns_in_phase >= max_turns(s)

    if k == "meet":
        if (done and s.topic) or at_cap:
            _go(s, "chat")
            if not (done and s.topic):
                out += _opener(s, "chat_again")
    elif k == "chat":
        if done or at_cap:
            _go(s, "plan")
            out += _opener(s, "plan")
    elif k == "plan":
        if done or at_cap:
            _go(s, "stage")
            out += _opener(s, "stage")
    elif k == "stage":
        gave = bool(r.get("gave_talk"))
        if gave:
            s.talks += 1
            out[0]["event"] = "clap"
            _go(s, "question")
            q = _ask(s, system_prompt(s), pip_question_prompt(s), 0.9)
            out += _lines_from(s, q) or [_say(s, FRIEND, "That was cool! What's your favourite part?")]
        elif at_cap:
            _go(s, "checkin")
            out += _opener(s, "checkin")
    elif k == "question":
        _go(s, "checkin")
        out += _opener(s, "checkin")
    elif k == "checkin":
        keep = r.get("keep_going")
        if keep is True:
            s.round += 1
            topic, question = TOPICS[(s.round - 2) % len(TOPICS)]
            s.topic, s.pip_question = topic, question
            _go(s, "chat")
            out += _opener(s, "new_topic")
        elif keep is False or at_cap:
            return _wrapup(s, out)
    elif k == "goodbye":
        if at_cap:
            _end(s, "finished")
            out.append(_say(s, COACH, CLOSING_LINE.format(**_names(s)), event="end"))
    return out


def parent_summary(s: Session) -> dict:
    who = {"child": "Kid", COACH: "Miss Lily", FRIEND: "Pip"}
    return {
        "conversation": [f"{who.get(sp, sp)}: {t}" for sp, t in s.transcript],
        "topic": s.topic,
        "rounds": s.round,
        "talks": s.talks,
        "skills": s.skills,
        "home_tip": s.home_tip,
        "child_said": [t for sp, t in s.transcript if sp == "child"],
        "mission": s.mission,
        "end_reason": s.end_reason,
        "models": s.models,
        "timing": _avg_timing(s),
    }


def _avg_timing(s: Session) -> dict:
    t = [x for x in s.timings if x]
    if not t:
        return {}
    avg = lambda k: int(sum(x.get(k, 0) for x in t) / len(t))
    return {"turns": len(t), "stt_ms": avg("stt_ms"), "ai_ms": avg("ai_ms"), "voice_ms": avg("voice_ms"),
            "slowest_ms": max(x.get("stt_ms", 0) + x.get("ai_ms", 0) + x.get("voice_ms", 0) for x in t)}
