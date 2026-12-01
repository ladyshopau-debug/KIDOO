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
from .scenario import (COACH, FRIEND, FALLBACK, REDIRECT_LINE, UNSAFE_LINE, DISTRESS_LINE, RETRY_LINE,
                       TIME_UP_LINE, CLOSING_LINE, DIRECTOR, HOOT_PERSONA, PHASES, Session, min_turns, max_turns,
                       line_words, director_prompt, goodbye_prompt, hoot_step_prompt, friend_question_prompt, feedback_prompt)

llm = llm_module  # replaced by a fake in tests
log = logging.getLogger("kidoo")
_pool = ThreadPoolExecutor(max_workers=8)
WHO = {"pip": FRIEND, "hoot": COACH}
BYE = re.compile(r"\b(bye|goodbye|good bye|see you|see ya|cya|ciao)\b", re.I)


def line(speaker, text, event=None):
    return {"speaker": speaker, "text": text, "event": event}


def new_session(age: int) -> tuple[Session, list]:
    age = 5 if age <= 5 else 7
    s = Session(id=uuid.uuid4().hex, age=age, started=time.time())
    return s, [_say(s, sp, txt) for sp, txt in s.phase.opener]


def _director(s: Session) -> str:
    return DIRECTOR.format(age=s.age, line_words=line_words(s.age))


def _hoot(s: Session) -> str:
    return HOOT_PERSONA.format(age=s.age, line_words=line_words(s.age))


def _end(s: Session, reason: str):
    s.ended = True
    s.end_reason = reason


def _clean_topic(raw) -> str | None:
    if not raw or str(raw).lower() in ("null", "none"):
        return None
    words = re.sub(r"[^A-Za-z0-9.' -]", " ", str(raw)).split()
    return " ".join(words[:4]) or None


def _clean_name(raw) -> str | None:
    if not raw or str(raw).lower() in ("null", "none", "unknown"):
        return None
    w = re.sub(r"[^A-Za-z'-]", "", str(raw).split()[0])
    return w[:15].capitalize() if len(w) >= 2 else None


def _classify(s: Session, text: str) -> str:
    try:
        r = llm.chat_json(safety.CLASSIFIER_PROMPT.format(age=s.age, stage_goal=s.phase.key),
                          f'Child said: "{text}"', temperature=0.0, fast=True)
        cat = r.get("category", "on_task")
        return cat if cat in {"on_task", "off_topic", "unsafe", "distress"} else "on_task"
    except Exception:
        return "on_task"  # the output filter still protects the reply


def _generate(s: Session) -> dict:
    try:
        if s.phase.key in ("meet", "explore"):
            r = llm.chat_json(_director(s), director_prompt(s), temperature=0.8)
        elif s.phase.key == "goodbye":
            r = llm.chat_json(_director(s), goodbye_prompt(s), temperature=0.7)
        else:
            r = llm.chat_json(_hoot(s), hoot_step_prompt(s), temperature=0.7)
    except Exception:
        r = {}
    m = r.get("_model", "none (backup lines)") if isinstance(r, dict) else "none (backup lines)"
    s.models[m] = s.models.get(m, 0) + 1
    return r if isinstance(r, dict) else {}


def _check(text, s: Session, limit: int):
    safe, reason = safety.check_output(str(text or ""), s.age, limit)
    if safe is None:
        log.info("line replaced: phase=%s reason=%s", s.phase.key, reason)
    return safe


def _say(s: Session, speaker: str, text: str, event=None):
    s.transcript.append((speaker, text))
    return line(speaker, text, event)


def _fallback(s: Session, key: str) -> list:
    return [_say(s, sp, txt) for sp, txt in FALLBACK[key]]


def _enter_next_phase(s: Session) -> list:
    s.phase_index += 1
    s.turns_in_phase = 0
    k = s.phase.key
    if k == "question":
        try:
            q = llm.chat_json(_director(s), friend_question_prompt(s), temperature=0.9).get("say", "")
        except Exception:
            q = ""
        q = _check(q, s, 22) or "Whoa, that was so cool! What's your favourite part?"
        return [_say(s, FRIEND, q)]
    if k == "feedback":
        try:
            r = llm.chat_json(_hoot(s), feedback_prompt(s), temperature=0.7)
        except Exception:
            r = {}
        fb = _check(r.get("say", ""), s, 60)
        mission = r.get("mission") or f"Say hi to someone and tell them about {s.topic or 'something you love'}."
        s.mission = str(mission)[:160]
        out = [_say(s, COACH, fb)] if fb else _fallback(s, "feedback")
        return out + _enter_next_phase(s)   # → goodbye
    if k == "explore" and not s.topic:
        return [_say(s, FRIEND, "Let's ask Hoot something! What should we ask Hoot about?")]
    name_comma = f"{s.kid_name}, " if s.kid_name else ""
    name_space = f" {s.kid_name}" if s.kid_name else ""
    lines = []
    for sp, txt in s.phase.opener:
        t = txt.format(topic=s.topic or "that", name_comma=name_comma, name_space=name_space)
        lines.append(_say(s, sp, t[0].upper() + t[1:]))
    return lines


def handle_turn(s: Session, child_text: str) -> list:
    if s.ended:
        return []
    if time.time() - s.started > config.session_minutes(s.age) * 60:
        _end(s, "time_up")
        return [_say(s, COACH, TIME_UP_LINE, event="end")]

    text = (child_text or "").strip()
    if safety.is_empty_or_noise(text):
        return [line(COACH, RETRY_LINE)]

    s.transcript.append(("child", text))
    s.turns_in_phase += 1
    k = s.phase.key

    if safety.is_distress(text):
        _end(s, "parent_needed")
        return [_say(s, COACH, DISTRESS_LINE, event="parent_needed")]

    # Safety check and reply are made at the same time; the reply is only used if the child is on task.
    f_cat = _pool.submit(_classify, s, text)
    f_reply = _pool.submit(_generate, s)
    cat = f_cat.result()
    log.info("turn: phase=%s turn=%d category=%s", k, s.turns_in_phase, cat)

    if cat == "distress":
        _end(s, "parent_needed")
        return [_say(s, COACH, DISTRESS_LINE, event="parent_needed")]
    if cat in ("off_topic", "unsafe"):
        out = [_say(s, COACH, REDIRECT_LINE if cat == "off_topic" else UNSAFE_LINE)]
        if s.turns_in_phase >= max_turns(s):
            out += _enter_next_phase(s)
        return out

    r = f_reply.result()
    name_space = f" {s.kid_name}" if s.kid_name else ""

    # --- goodbye: the session only ends when the kid says bye (or after a few turns) ---
    if k == "goodbye":
        if BYE.search(text) or s.turns_in_phase >= max_turns(s):
            out = [_say(s, COACH, CLOSING_LINE.format(name_space=name_space), event="end")]
            _end(s, "finished")
            return out
        out = []
        for item in (r.get("lines") or [])[:2]:
            speaker = WHO.get(str(item.get("who", "")).lower()) if isinstance(item, dict) else None
            safe = _check(item.get("say"), s, line_words(s.age) + 6) if speaker else None
            if safe:
                out.append(_say(s, speaker, safe))
        return out or [_say(s, FRIEND, "It's time to go now. Can you say bye?")]

    # --- meet / explore: short lines from Pip and/or Hoot ---
    if k in ("meet", "explore"):
        s.kid_name = s.kid_name or _clean_name(r.get("kid_name"))
        s.topic = s.topic or _clean_topic(r.get("topic"))
        out = []
        for item in (r.get("lines") or [])[:2]:
            if not isinstance(item, dict):
                continue
            speaker = WHO.get(str(item.get("who", "")).lower())
            safe = _check(item.get("say"), s, line_words(s.age) + 6) if speaker else None
            if safe:
                out.append(_say(s, speaker, safe))
        if not out:
            out = _fallback(s, k)
        done = bool(r.get("phase_done")) and s.turns_in_phase >= min_turns(s)
        if k == "meet":
            done = done and bool(s.topic)
        if done or s.turns_in_phase >= max_turns(s):
            if k == "meet" and done:
                # The model already started the topic (Hoot's first fact) — just switch phase.
                s.phase_index += 1
                s.turns_in_phase = 0
            else:
                out += _enter_next_phase(s)
        return out

    # --- plan / stage / question: Hoot ---
    say = _check(r.get("say"), s, line_words(s.age) * 2)
    out = [_say(s, COACH, say)] if say else _fallback(s, k)
    gave_talk = bool(r.get("gave_talk"))
    if k == "stage" and gave_talk:
        out[0]["event"] = "clap"
    if k == "stage":
        # Only move on when the kid really gave a talk (or after 3 tries, gently).
        advance = gave_talk or s.turns_in_phase >= max_turns(s)
    else:
        advance = (bool(r.get("advance")) and s.turns_in_phase >= min_turns(s)) \
            or k == "question" or s.turns_in_phase >= max_turns(s)
    if advance:
        out += _enter_next_phase(s)
    return out


def parent_summary(s: Session) -> dict:
    who = {"child": "Kid", COACH: "Hoot", FRIEND: "Pip"}
    return {
        "conversation": [f"{who.get(sp, sp)}: {t}" for sp, t in s.transcript],
        "topic": s.topic,
        "child_said": [t for sp, t in s.transcript if sp == "child"],
        "mission": s.mission,
        "end_reason": s.end_reason,
        "models": s.models,
    }
