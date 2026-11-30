"""One turn of the practice: child's words in → list of lines to speak out.

Pure logic (no web, no audio) so it can be tested without network.
"""
import re
import time
import uuid

from . import config, safety
from . import llm as llm_module
from .scenario import (COACH, FRIEND, FALLBACK, REDIRECT_LINE, UNSAFE_LINE, DISTRESS_LINE,
                       RETRY_LINE, TIME_UP_LINE, PERSONA, Session, step_prompt,
                       friend_question_prompt, feedback_prompt)

llm = llm_module  # replaced by a fake in tests


def line(speaker, text, event=None):
    return {"speaker": speaker, "text": text, "event": event}


def new_session(age: int) -> tuple[Session, list]:
    age = 5 if age <= 5 else 7
    s = Session(id=uuid.uuid4().hex, age=age, started=time.time())
    first = s.stage.opener
    s.transcript.append((COACH, first))
    return s, [line(COACH, first)]


def _persona(s: Session) -> str:
    return PERSONA.format(age=s.age, max_words=safety.max_words(s.age))


def _end(s: Session, reason: str):
    s.ended = True
    s.end_reason = reason


def _clean_topic(raw: str) -> str:
    words = re.sub(r"[^A-Za-z' ]", " ", raw or "").split()
    return " ".join(words[:4]) or "it"


def _classify(s: Session, text: str) -> str:
    try:
        r = llm.chat_json(safety.CLASSIFIER_PROMPT.format(age=s.age, stage_goal=s.stage.goal),
                          f'Child said: "{text}"', temperature=0.0)
        cat = r.get("category", "on_task")
        return cat if cat in {"on_task", "off_topic", "unsafe", "distress"} else "on_task"
    except Exception:
        return "on_task"  # the output filter still protects the reply


def _safe(text, s: Session, fallback: str) -> str:
    return text if safety.output_ok(text, s.age) else fallback


def _say(s: Session, speaker: str, text: str, event=None):
    s.transcript.append((speaker, text))
    return line(speaker, text, event)


def _enter_next_stage(s: Session) -> list:
    s.stage_index += 1
    s.turns_in_stage = 0
    st = s.stage
    if st.key == "question":
        try:
            q = llm.chat_json("You write one short line for a children's game.", friend_question_prompt(s)).get("say", "")
        except Exception:
            q = ""
        q = _safe(q, s, "Wow! Do you love it a lot?")
        if len(q.split()) > 15:
            q = "Wow! Do you love it a lot?"
        return [_say(s, FRIEND, q)]
    if st.key == "feedback":
        try:
            r = llm.chat_json(_persona(s), feedback_prompt(s))
        except Exception:
            r = {}
        fb = _safe(r.get("say", ""), s, FALLBACK["feedback"])
        mission = r.get("mission") or f"Tell your family about {s.topic or 'it'} at dinner tonight."
        s.mission = mission[:120]
        _end(s, "finished")
        return [_say(s, COACH, fb, event="end")]
    return [_say(s, st.opener_speaker, st.opener)]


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
    key = s.stage.key

    # Layer 2: input checks
    if safety.is_distress(text) or (cat := _classify(s, text)) == "distress":
        _end(s, "parent_needed")
        return [_say(s, COACH, DISTRESS_LINE, event="parent_needed")]

    if cat in ("off_topic", "unsafe"):
        base = REDIRECT_LINE if cat == "off_topic" else UNSAFE_LINE
        out = [_say(s, COACH, f"{base} {FALLBACK[key]}" if key not in ("question", "feedback") else base)]
        if s.turns_in_stage >= config.MAX_TURNS_PER_STAGE:
            out += _enter_next_stage(s)
        return out

    # On task: the AI writes one line for this step only.
    try:
        r = llm.chat_json(_persona(s), step_prompt(s, text))
    except Exception:
        r = {}
    say = _safe(str(r.get("say", "")), s, FALLBACK[key])
    advance = bool(r.get("advance")) or key in ("stage", "question") \
        or s.turns_in_stage >= config.MAX_TURNS_PER_STAGE
    if key == "topic" and advance:
        s.topic = _clean_topic(r.get("topic") or text)

    out = [_say(s, COACH, say, event="clap" if key == "stage" else None)]
    if advance:
        out += _enter_next_stage(s)
    return out


def parent_summary(s: Session) -> dict:
    return {
        "topic": s.topic,
        "child_said": [t for sp, t in s.transcript if sp == "child"],
        "mission": s.mission,
        "end_reason": s.end_reason,
    }
