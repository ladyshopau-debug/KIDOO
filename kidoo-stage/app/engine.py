"""One turn of the practice: child's words in → list of lines to speak out.

Pure logic (no web, no audio) so it can be tested without network.
"""
import logging
import re
import time
import uuid
from concurrent.futures import ThreadPoolExecutor

from . import config, safety
from . import llm as llm_module
from .scenario import (COACH, FRIEND, FALLBACK, REDIRECT_LINE, UNSAFE_LINE, DISTRESS_LINE,
                       RETRY_LINE, TIME_UP_LINE, TIP_GAP, PIP_PERSONA, HOOT_PERSONA, Session, max_turns,
                       min_turns, peer_prompt, hoot_step_prompt, friend_question_prompt, feedback_prompt)

llm = llm_module  # replaced by a fake in tests
log = logging.getLogger("kidoo")
_pool = ThreadPoolExecutor(max_workers=8)


def line(speaker, text, event=None):
    return {"speaker": speaker, "text": text, "event": event}


def new_session(age: int) -> tuple[Session, list]:
    age = 5 if age <= 5 else 7
    s = Session(id=uuid.uuid4().hex, age=age, started=time.time())
    out = []
    for speaker, text in s.stage.opener:
        s.transcript.append((speaker, text))
        out.append(line(speaker, text))
    return s, out


def _hoot(s: Session) -> str:
    return HOOT_PERSONA.format(age=s.age, max_words=safety.max_words(s.age))


def _pip(s: Session) -> str:
    return PIP_PERSONA.format(age=s.age)


def _end(s: Session, reason: str):
    s.ended = True
    s.end_reason = reason


def _clean_topic(raw: str) -> str:
    words = re.sub(r"[^A-Za-z0-9.' -]", " ", raw or "").split()
    return " ".join(words[:4]) or "that"


def _classify(s: Session, text: str) -> str:
    try:
        r = llm.chat_json(safety.CLASSIFIER_PROMPT.format(age=s.age, stage_goal=s.stage.goal),
                          f'Child said: "{text}"', temperature=0.0, fast=True)
        cat = r.get("category", "on_task")
        return cat if cat in {"on_task", "off_topic", "unsafe", "distress"} else "on_task"
    except Exception:
        return "on_task"  # the output filter still protects the reply


def _generate(s: Session) -> dict:
    try:
        if s.stage.key == "peer":
            return llm.chat_json(_pip(s), peer_prompt(s), temperature=0.9)
        return llm.chat_json(_hoot(s), hoot_step_prompt(s), temperature=0.8)
    except Exception:
        return {}


def _safe(text, s: Session, fallback: str, limit=None) -> str:
    safe, reason = safety.check_output(str(text or ""), s.age, limit)
    if safe is None:
        # Logged without any of the child's words — just why a backup line was used.
        log.info("backup line used: stage=%s reason=%s", s.stage.key, reason)
        return fallback
    return safe


def _say(s: Session, speaker: str, text: str, event=None):
    s.transcript.append((speaker, text))
    return line(speaker, text, event)


def _enter_next_stage(s: Session) -> list:
    s.stage_index += 1
    s.turns_in_stage = 0
    st = s.stage
    if st.key == "question":
        try:
            q = llm.chat_json(_pip(s), friend_question_prompt(s), temperature=0.9).get("say", "")
        except Exception:
            q = ""
        return [_say(s, FRIEND, _safe(q, s, "Whoa, that was so cool! What's your favourite part?", limit=24))]
    if st.key == "feedback":
        try:
            r = llm.chat_json(_hoot(s), feedback_prompt(s), temperature=0.7)
        except Exception:
            r = {}
        fb = _safe(r.get("say", ""), s, FALLBACK["feedback"], limit=65)
        mission = r.get("mission") or f"Start a chat with someone at school about {s.topic or 'something you love'}."
        s.mission = str(mission)[:160]
        _end(s, "finished")
        return [_say(s, COACH, fb, event="end")]
    return [_say(s, sp, txt.format(topic=s.topic or "that")) for sp, txt in st.opener]


def handle_turn(s: Session, child_text: str) -> list:
    if s.ended:
        return []
    if time.time() - s.started > config.SESSION_MINUTES * 60:
        _end(s, "time_up")
        return [_say(s, COACH, TIME_UP_LINE, event="end")]

    text = (child_text or "").strip()
    if safety.is_empty_or_noise(text):
        return [line(COACH, RETRY_LINE)]

    s.transcript.append(("child", text))
    s.turns_in_stage += 1
    s.total_turns += 1
    st = s.stage
    cap = max_turns(st, s.age)

    if safety.is_distress(text):
        _end(s, "parent_needed")
        return [_say(s, COACH, DISTRESS_LINE, event="parent_needed")]

    # Classifier and reply run at the same time to keep it quick; the reply is only
    # used if the classifier says the child is on task.
    f_cat = _pool.submit(_classify, s, text)
    f_reply = _pool.submit(_generate, s)
    cat = f_cat.result()
    log.info("turn: stage=%s turn=%d category=%s", st.key, s.turns_in_stage, cat)

    if cat == "distress":
        _end(s, "parent_needed")
        return [_say(s, COACH, DISTRESS_LINE, event="parent_needed")]

    if cat in ("off_topic", "unsafe"):
        base = REDIRECT_LINE if cat == "off_topic" else UNSAFE_LINE
        out = [_say(s, COACH, base)]
        if s.turns_in_stage >= cap:
            out += _enter_next_stage(s)
        return out

    r = f_reply.result()

    if st.key == "peer":
        pip = _safe(r.get("pip_say", ""), s, FALLBACK["peer"], limit=30)
        ready = bool(r.get("ready")) and s.turns_in_stage >= min_turns(st, s.age)
        advance = ready or s.turns_in_stage >= cap
        out = [_say(s, FRIEND, pip)]
        tip = r.get("hoot_tip")
        if (not advance and tip and str(tip).lower() != "null"
                and s.total_turns - s.last_tip_turn >= TIP_GAP):
            safe_tip, _ = safety.check_output(str(tip), s.age, 22)
            if safe_tip:
                out.append(_say(s, COACH, safe_tip, event="whisper"))
                s.last_tip_turn = s.total_turns
        if advance:
            s.topic = _clean_topic(r.get("topic") or s.topic or text)
            out += _enter_next_stage(s)
        return out

    limit = 30 if st.key in ("stage", "question") else None
    say = _safe(r.get("say", ""), s, FALLBACK[st.key], limit)
    advance = (bool(r.get("advance")) and s.turns_in_stage >= min_turns(st, s.age)) \
        or st.key in ("stage", "question") or s.turns_in_stage >= cap
    out = [_say(s, COACH, say, event="clap" if st.key == "stage" else None)]
    if advance:
        out += _enter_next_stage(s)
    return out


def parent_summary(s: Session) -> dict:
    who = {"child": "Kid", COACH: "Hoot", FRIEND: "Pip"}
    return {
        "conversation": [f"{who.get(sp, sp)}: {t}" for sp, t in s.transcript],
        "topic": s.topic,
        "child_said": [t for sp, t in s.transcript if sp == "child"],
        "mission": s.mission,
        "end_reason": s.end_reason,
    }
