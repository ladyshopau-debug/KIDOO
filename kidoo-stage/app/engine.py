"""One turn of the session: child's words in → list of lines to speak out.

Pure logic (no web, no audio) so it can be tested without network.
"""
import logging
import re
import time
import uuid

from . import safety
from . import llm as llm_module
from .pictures import PICTURES, find_picture
from .scenario import (COACH, FRIEND, FALLBACK, FALLBACKS, opening, greeting, MISTAKE_HELP, REDIRECT_LINE, UNSAFE_LINE, DISTRESS_LINE, RETRY_LINE, CLOSING_LINE,
                       SAFE_PAUSE_LINE, OPENING, PHASE_OPENERS, CORRECTION_GAP, WRAP_WARNING_SECONDS, CHAT_TOPICS,
                       TALK_TOPICS, SKILL_KEYS, HELP_TEXT, PIP_MISTAKE_NOW, PIP_MISTAKE_FOLLOW, Session, min_turns,
                       max_turns, line_words, system_prompt, turn_prompt, pip_question_prompt, wrapup_prompt)

llm = llm_module  # replaced by a fake in tests
log = logging.getLogger("kidoo")
WHO = {"teacher": COACH, "miss lily": COACH, "lily": COACH, "pip": FRIEND}
BYE = re.compile(r"\b(bye|goodbye|good bye|see you|see ya|cya|ciao)\b", re.I)
STOP = re.compile(r"\b(stop|that'?s enough|enough for today|i'?m done|i'?m finished|no more|i want to go|i wanna go|"
                  r"i want to stop|go to bed|that'?s all for today)\b", re.I)
QUESTION_START = re.compile(r"^(what|why|how|where|when|who|which|do|does|did|can|could|are|is|have|has|will|would|wanna|want)\b", re.I)
GREETING = re.compile(r"\b(hi|hello|hey|g'?day|good morning|my name is|i'?m [a-z]+)\b", re.I)
YES_RE = re.compile(r"^\W*(yes|yeah|yep|yup|ok|okay|keep going|more|again|continue|let'?s keep going|i want more)\b", re.I)
NO_RE = re.compile(r"^\W*(no|nope|nah|enough|stop|finish|i'?m done|that'?s enough|no thanks)\b", re.I)
KEEP_RE = re.compile(r"\b(keep going|keep playing|keep talking|(want|wanna) (to )?(talk |do |play |chat )?(some )?more|"
                     r"do more|play more|talk more|more please|play again|again please|not finished|"
                     r"don'?t (want to )?stop|not stop|wanna keep)\b|^\W*more\W*$", re.I)
NAME_FIX = re.compile(r"\b(?:i'?m|i am|my name is|my name'?s|call me)\s+([A-Za-z][A-Za-z'-]+)", re.I)
NOT_A_NAME = {"not", "a", "an", "going", "good", "fine", "ok", "okay", "five", "seven", "here", "done", "finished",
              "enough", "sorry", "happy", "sad", "tired", "playing", "the", "so", "very", "just", "still", "big",
              "little", "pip", "lily", "miss", "my", "his", "her", "your", "mum", "mom", "dad", "brother", "sister"}
INTERJECTION = re.compile(r"^(cool|wow|whoa|awesome|yay|nice|ooh)\b[,!.]*\s*([A-Z][a-z]+[,!.]\s*)?", re.I)


# ---------------------------------------------------------------- helpers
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
            "talk_topic": s.talk_topic or "something you love",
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
    s.help_level = 0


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


def new_session(age: int, minutes: int = 20, gender: str = "girl", history=None, hour=None) -> tuple[Session, list]:
    age = 5 if age <= 5 else 7
    minutes = max(5, min(30, int(minutes or 20)))
    gender = "boy" if str(gender).lower() == "boy" else "girl"
    s = Session(id=uuid.uuid4().hex, age=age, started=time.time(), minutes=minutes, gender=gender)
    s.history = [h for h in (history or []) if isinstance(h, dict)][-6:]
    s.talk_topic = TALK_TOPICS[0]
    s.day_part = greeting(hour)[1]
    s.hour = hour
    return s, [_say(s, sp, t) for sp, t in opening(hour)]


# ---------------------------------------------------------------- AI call
def _ask(s: Session, system: str, user: str, temperature=0.8) -> dict:
    try:
        r = llm.chat_json(system, user, temperature=temperature)
    except Exception as e:
        s.errors.append(f"AI call failed: {type(e).__name__}")
        r = {}
    r = r if isinstance(r, dict) else {}
    m = r.get("_model", "none (backup lines)") if r else "none (backup lines)"
    s.models[m] = s.models.get(m, 0) + 1
    return r


def _lines_from(s: Session, r: dict) -> list:
    """Validated lines from the AI (max 2). Nothing is added to the transcript yet."""
    out = []
    for item in (r.get("lines") or [])[:2]:
        if not isinstance(item, dict):
            continue
        speaker = WHO.get(str(item.get("who", "")).strip().lower())
        if not speaker:
            continue
        safe, reason = safety.check_output(str(item.get("say") or ""), s.age, line_words(s.age) + 6)
        if safe:
            out.append([speaker, safe])
        else:
            log.info("line replaced: phase=%s reason=%s", s.phase_key, reason)
    return out


def _norm(q: str) -> str:
    return re.sub(r"[^a-z ]", "", q.lower()).replace(" your ", " ").strip()


def _tidy_turn(s: Session, lines: list) -> list:
    """Stop after the first question to the kid, and never repeat a question asked in the last few turns."""
    recent_q = {_norm(p) for sp, t in s.transcript[-10:] if sp != "child"
                for p in re.split(r"(?<=[.!?])\s+", t) if p.endswith("?")}
    out = []
    for sp, t in lines:
        parts = re.split(r"(?<=[.!?])\s+", t.strip())
        kept = [p for p in parts if not (p.endswith("?") and _norm(p) in recent_q)]
        if not kept:
            continue
        out.append([sp, " ".join(kept)])
        if kept[-1].endswith("?"):
            break                      # the kid gets to answer now
    return out


def _kid_addressed_pip(s: Session, text: str) -> bool:
    if re.search(r"\b(pip|peep|pep)\b", text, re.I):
        return True
    last = next((sp for sp, _ in reversed(s.transcript[:-1]) if sp != "child"), None)
    is_q = "?" in text or bool(QUESTION_START.match(text.strip()))
    return s.phase_key == "chat" and is_q and last == FRIEND


def _vary_pip(s: Session, lines: list):
    """Pip shouldn't open every line with 'Cool!' — drop a repeated interjection."""
    prev = [t for sp, t in s.transcript if sp == FRIEND][-3:]
    used = {INTERJECTION.match(p).group(1).lower() for p in prev if INTERJECTION.match(p)}
    for l in lines:
        if l[0] == FRIEND:
            m = INTERJECTION.match(l[1])
            if m and (m.group(1).lower() in used or m.group(1).lower() in ("cool", "wow")):
                rest = l[1][m.end():].strip()
                if rest:
                    l[1] = rest[0].upper() + rest[1:]


def _drop_dangling_question(lines: list):
    """When the activity is about to change, don't leave a question hanging."""
    while lines and lines[-1][1].rstrip().endswith("?"):
        parts = re.split(r"(?<=[.!?])\s+", lines[-1][1].strip())
        keep = [p for p in parts if not p.endswith("?")]
        if keep:
            lines[-1][1] = " ".join(keep)
            break
        lines.pop()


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
    """Feedback + mission + sticker from Miss Lily, then Pip says bye. Ends when the kid says bye (or soon after)."""
    out = list(lead_in or [])
    r = _ask(s, system_prompt(s), wrapup_prompt(s), 0.7)
    fb, _ = safety.check_output(str(r.get("say") or ""), s.age, 60)
    out.append(_say(s, COACH, fb or "You worked really hard today. This week, try saying hi to someone and asking them a question!"))
    s.mission = str(r.get("mission") or "Say hi to someone and ask them a question.")[:160]
    s.home_tip = str(r.get("home_tip") or "Ask your child one question about their day, then let them ask you one back.")[:240]
    a = r.get("analysis") if isinstance(r.get("analysis"), dict) else {}
    s.analysis = {k: str(a.get(k) or "")[:600] for k in ("strengths", "needed_help", "trend", "next_goal")}
    s.wrapping_up = True
    s.resume_phase = None
    if not s.sticker_given:
        s.sticker_given = True
        out += _opener(s, "sticker")
        out[-1]["event"] = "sticker"
    _go(s, "goodbye")
    return out + _opener(s, "goodbye")


# ---------------------------------------------------------------- one turn
def handle_turn(s: Session, child_text: str) -> list:
    if s.ended:
        return []
    elapsed = time.time() - s.started
    limit = s.minutes * 60
    if elapsed > limit + 180:            # hard stop, even mid-goodbye
        _end(s, "time_up")
        return [_say(s, COACH, CLOSING_LINE.format(**_names(s)), event="end")]

    text = (child_text or "").strip()
    if safety.is_empty_or_noise(text) and not (s.phase_key == "goodbye" and BYE.search(text)):
        return [line(COACH, RETRY_LINE)]

    s.transcript.append(("child", text))
    s.turns_in_phase += 1
    s.total_turns += 1
    k = s.phase_key

    if safety.is_distress(text):
        _end(s, "parent_needed")
        return [_say(s, COACH, DISTRESS_LINE, event="parent_needed")]
    _fix_name(s, text)                    # "I'm not Elizabeth, I'm Ryan" — before any closing line uses the name

    # Goodbye, but the kid wants more: keep going if there's time.
    if k == "goodbye" and KEEP_RE.search(text) and s.end_reason != "stop":
        if limit - elapsed > 180:
            s.wrapping_up = False
            s.final_talk = False
            return _new_round(s, "resume")
        return _opener(s, "no_time") + [_say(s, COACH, "Can you say bye to Pip?")]

    # Goodbye: end on "bye" (or a second "stop").
    if k == "goodbye" and (BYE.search(text) or STOP.search(text)):
        _end(s, "finished")
        return [_say(s, COACH, CLOSING_LINE.format(**_names(s)), event="end")]

    # The kid wants to stop: finish warmly right now, in any phase.
    if k != "goodbye" and STOP.search(text) and not KEEP_RE.search(text):
        s.end_reason = "stop"
        return _wrapup(s, _opener(s, "stop_ack"))
    # "Bye" in the middle of a chat (often just a passing word): ask first, with the 👍 / 🛑 buttons.
    # (Not during the talk: kids often end a talk with "bye!")
    if k in ("chat", "plan") and BYE.search(text) and not s.pip_mistake_pending:
        s.resume_phase = k
        _go(s, "checkin")
        return _opener(s, "bye_check")

    # Check-in: a plain yes/no (or a tap on the 👍 / 🛑 buttons) needs no AI. "Keep going" is checked first,
    # so "No, keep going!" means keep going.
    if k == "checkin":
        if KEEP_RE.search(text) or YES_RE.search(text):
            return _advance(s, k, {"keep_going": True})
        if NO_RE.search(text):
            return _wrapup(s, [])

    # Build the instruction for this turn.
    extra = ""
    if k == "chat" and s.pip_mistake_pending:
        extra = PIP_MISTAKE_FOLLOW.format(name=s.kid_name or "the kid", mistake=s.pip_mistake_pending,
                                          help=MISTAKE_HELP[min(3, s.mistake_turns + 1)])
    elif (k == "chat" and s.turns_in_phase == 2 and s.pip_mistakes < (1 if s.round == 1 else 2)
          and s.kid_name):
        extra = PIP_MISTAKE_NOW.format(name=s.kid_name)
    addressed_pip = _kid_addressed_pip(s, text)
    if addressed_pip:
        extra += " The kid spoke to PIP: the FIRST line must be Pip answering."
    correction_ok = (k in ("meet", "chat", "plan", "checkin") and not s.pip_mistake_pending
                     and s.total_turns - s.last_correction_turn >= CORRECTION_GAP)

    r = _ask(s, system_prompt(s), turn_prompt(s, correction_ok, extra))
    lines = _tidy_turn(s, _lines_from(s, r))
    if addressed_pip and lines and lines[0][0] != FRIEND:
        # Enforce: when the kid talks to Pip, Pip answers. Reorder if Pip did answer; ask again only if Pip didn't.
        if any(sp == FRIEND for sp, _ in lines):
            lines.sort(key=lambda l: l[0] != FRIEND)
        else:
            r2 = _ask(s, system_prompt(s), turn_prompt(s, correction_ok, extra + " IMPORTANT: Pip must answer first."))
            lines2 = _lines_from(s, r2)
            if lines2 and lines2[0][0] == FRIEND:
                r, lines = r2, lines2

    cat = r.get("safety", "on_task") if r else "unknown"
    log.info("turn: phase=%s turn=%d safety=%s", k, s.turns_in_phase, cat)

    if cat == "distress":
        _end(s, "parent_needed")
        return [_say(s, COACH, DISTRESS_LINE, event="parent_needed")]
    if r.get("wants_to_stop") is True and k not in ("goodbye", "checkin"):
        s.end_reason = "stop"
        return _wrapup(s, _opener(s, "stop_ack"))
    if not r:
        # The AI didn't answer at all: say something safe, never an unchecked line.
        return [_say(s, COACH, SAFE_PAUSE_LINE)]
    if cat in ("off_topic", "unsafe"):
        out = [_say(s, COACH, REDIRECT_LINE if cat == "off_topic" else UNSAFE_LINE)]
        if s.turns_in_phase >= max_turns(s):
            out += _advance(s, k, {}, force=True)
        return out

    # On task.
    if not s.kid_name:                     # later name changes only come from the kid's own words (_fix_name)
        s.kid_name = _clean_name(r.get("kid_name"))
    if k in ("meet", "chat") and not s.topic:
        s.topic = _clean_topic(r.get("topic"))
    if r.get("corrected") and correction_ok:
        s.last_correction_turn = s.total_turns
    _count_skills(s, text, r)

    # Pip's deliberate mistake: start / follow up.
    if extra.startswith("SPECIAL THIS TURN (learning by teaching)"):
        if r.get("pip_mistake") and str(r.get("pip_mistake")).lower() != "null":
            s.pip_mistake_pending = str(r.get("pip_mistake"))[:120]
            s.pip_mistakes += 1
            s.mistake_turns = 0
    elif s.pip_mistake_pending and k == "chat" and "SPECIAL THIS TURN:" in extra:
        s.mistake_turns += 1
        if r.get("step_done") or s.mistake_turns >= 3:
            s.support_log.append(("fixing Pip's mistake", min(3, max(int(r.get("support_used") or 0), s.mistake_turns - 1))))
            s.pip_mistake_pending = None

    _vary_pip(s, lines)
    transition = _will_advance(s, k, r)
    # Last few minutes: answer the kid, then finish the chat with one short talk (so the session ends on a success).
    if (k in ("meet", "chat") and limit - elapsed <= 180 and not s.final_talk and not s.pip_mistake_pending):
        s.final_talk = True
        transition = True
    if transition and (k != "meet" or s.final_talk or not s.topic):   # meet → chat is one conversation: the question stays
        _drop_dangling_question(lines)
    pic = None
    key = find_picture(text, *(t for _, t in lines))
    if key and key != s.last_picture and key in PICTURES:
        s.last_picture = key
        pic = {"emoji": PICTURES[key][0], "label": PICTURES[key][1]}
    out = [_say(s, sp, t, picture=pic if i == 0 else None) for i, (sp, t) in enumerate(lines)] or \
        [_say(s, *FALLBACKS.get(k, FALLBACK))]

    # Time: a warning near the end, then a warm wrap-up (never a sudden cut).
    if not s.wrapping_up and k != "goodbye":
        finishing_talk = k in ("plan", "stage", "question") and elapsed < limit + 150
        if elapsed > limit and not finishing_talk:
            _drop_dangling_question_out(s, out)
            return _wrapup(s, out + [_say(s, COACH, "Oh, look at the time! That's all for today.")])

    if transition:
        if k == "stage" and r.get("step_done"):
            out[0]["event"] = "clap"          # applause only for a real talk
        out += _advance(s, k, r)
    elif k in ("plan", "stage"):
        s.help_level = min(3, s.help_level + 1)     # least-to-most: a bit more help next time
    elif k == "goodbye" and s.turns_in_phase >= max_turns(s):
        _end(s, "finished")
        out.append(_say(s, COACH, CLOSING_LINE.format(**_names(s)), event="end"))
    return out


def stt_hint(s: Session) -> str:
    """Words the speech recogniser should expect right now (Whisper 'prompt')."""
    words = ["Pip", "Miss Lily"] + ([s.kid_name] if s.kid_name else []) + \
            [w for w in (s.topic, s.talk_topic) if w]
    return f"A {s.age}-year-old child talking with {', '.join(words)}."


RESUME_LINES = {"chat": (FRIEND, "Yay! So what else do you like doing?"),
                "plan": (COACH, "So, what do you want to tell the class?")}


def _new_round(s: Session, opener: str) -> list:
    s.round += 1
    topic, question = CHAT_TOPICS[(s.round - 2) % len(CHAT_TOPICS)]
    s.topic, s.pip_question = topic, question
    s.talk_topic = TALK_TOPICS[(s.round - 1) % len(TALK_TOPICS)]
    _go(s, "chat")
    return _opener(s, opener)


def _fix_name(s: Session, text: str) -> bool:
    """'I'm not Elizabeth, I'm Ryan' / 'Elizabeth, I'm Ryan' / 'My name is Ryan' → use the new name from now on.

    'I'm Batman', 'I'm happy' or 'It's Pizza' never rename the kid: 'I'm X' only counts when the kid also says the old
    name (correcting it) or says 'my name is'.
    """
    if not s.kid_name:
        return False
    low = text.lower()
    old = s.kid_name.lower()
    mentions_old = re.search(rf"\b{re.escape(old)}\b", low) is not None
    for m in NAME_FIX.finditer(text):
        w = re.sub(r"'s$", "", m.group(1)).strip("'-")
        if len(w) < 2 or w.lower() in NOT_A_NAME or w.lower() == old:
            continue
        explicit = re.match(r"(my name is|my name'?s|call me)", m.group(0), re.I)
        if explicit or (mentions_old and w[0].isupper()):
            s.kid_name = w[:15].capitalize()
            return True
    return False


def _drop_dangling_question_out(s: Session, out: list):
    """Remove a question that would be left hanging (whole line, or just the question sentence)."""
    if not out or not out[-1]["text"].rstrip().endswith("?"):
        return
    parts = re.split(r"(?<=[.!?])\s+", out[-1]["text"].strip())
    keep = [p for p in parts if not p.endswith("?")]
    if keep:
        out[-1]["text"] = " ".join(keep)
        s.transcript[-1] = (s.transcript[-1][0], out[-1]["text"])
    elif len(out) > 1:
        out.pop()
        s.transcript.pop()


def _will_advance(s: Session, k: str, r: dict) -> bool:
    done = bool(r.get("step_done")) and s.turns_in_phase >= min_turns(s)
    cap = s.turns_in_phase >= max_turns(s)
    if k == "meet":
        return (done and bool(s.topic)) or cap
    if k == "chat":
        return (done or cap) and not s.pip_mistake_pending
    if k in ("plan", "stage"):
        # least-to-most: the step ends when the kid did it (at any help level), or after "together" was tried
        return done or (s.help_level >= 3 and s.turns_in_phase >= 4) or cap
    if k == "question":
        return True
    if k == "checkin":
        return r.get("keep_going") in (True, False) or cap
    return False


def _advance(s: Session, k: str, r: dict, force: bool = False) -> list:
    out = []
    if k in ("meet", "chat") and s.final_talk:
        _go(s, "plan")
        out += _opener(s, "final_talk")
    elif k == "meet":
        _go(s, "chat")
        if not s.topic or force:
            out += _opener(s, "chat_again")
    elif k == "chat":
        if s.round == 1 and s.topic:
            s.talk_topic = s.topic           # first talk: what the kid already loves (follow the child's lead)
        _go(s, "plan")
        out += _opener(s, "plan")
    elif k == "plan":
        s.support_log.append(("getting ready for the talk", min(3, max(int(r.get("support_used") or 0), s.help_level))))
        _go(s, "stage")
        out += _opener(s, "stage")
    elif k == "stage":
        did = bool(r.get("step_done"))
        s.support_log.append(("giving the talk", min(3, max(int(r.get("support_used") or 0), s.help_level))))
        if did:
            s.talks += 1
        if not did and s.final_talk:
            return _wrapup(s, out)
        _go(s, "question" if did else "checkin")
        if did:
            q = _ask(s, system_prompt(s), pip_question_prompt(s), 0.9)
            ql = _lines_from(s, q)
            out += [_say(s, sp, t) for sp, t in ql] or [_say(s, FRIEND, "What was your favourite part?")]
        else:
            out += _opener(s, "checkin")
    elif k == "question":
        if s.final_talk:
            return _wrapup(s, out)
        _go(s, "checkin")
        out += _opener(s, "checkin")
    elif k == "checkin":
        keep = r.get("keep_going")
        if keep is True and (s.minutes * 60 - (time.time() - s.started)) <= 300:
            s.final_talk = True                       # not enough time for a full round: one quick talk
            s.resume_phase = None
            s.round += 1
            s.talk_topic = TALK_TOPICS[(s.round - 1) % len(TALK_TOPICS)]
            _go(s, "plan")
            out += _opener(s, "final_talk")
        elif keep is True and s.resume_phase:
            back, s.resume_phase = s.resume_phase, None
            _go(s, back)
            out += [_say(s, COACH, "Great, let's keep going!"), _say(s, *RESUME_LINES[back])]
        elif keep is True:
            out += _new_round(s, "new_topic")
        else:
            return _wrapup(s, out)
    return out


def parent_summary(s: Session) -> dict:
    who = {"child": "Kid", COACH: "Miss Lily", FRIEND: "Pip"}
    from .scenario import HELP_LEVELS
    return {
        "conversation": [f"{who.get(sp, sp)}: {t}" for sp, t in s.transcript],
        "topic": s.topic,
        "talk_topic": s.talk_topic,
        "rounds": s.round,
        "talks": s.talks,
        "skills": s.skills,
        "support": [{"step": step, "level": lvl, "label": HELP_LEVELS[lvl]} for step, lvl in s.support_log],
        "analysis": s.analysis,
        "home_tip": s.home_tip,
        "child_said": [t for sp, t in s.transcript if sp == "child"],
        "mission": s.mission,
        "end_reason": s.end_reason,
        "models": s.models,
        "errors": s.errors[-20:],
        "stt_empty": s.stt_empty,
        "phone_hour": s.hour,
        "timing": _avg_timing(s),
    }


def _avg_timing(s: Session) -> dict:
    t = [x for x in s.timings if x]
    if not t:
        return {}
    avg = lambda k: int(sum(x.get(k, 0) for x in t) / len(t))
    return {"turns": len(t), "stt_ms": avg("stt_ms"), "ai_ms": avg("ai_ms"), "voice_ms": avg("voice_ms"),
            "slowest_ms": max(x.get("stt_ms", 0) + x.get("ai_ms", 0) + x.get("voice_ms", 0) for x in t)}
