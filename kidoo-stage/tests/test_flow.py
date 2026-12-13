"""Offline tests: the Groq and TTS calls are replaced by fakes."""
import os
os.environ["APP_PASSWORD"] = "test-pw"

import time
import pytest
from fastapi.testclient import TestClient

from app import engine, main, safety, tts
from app.scenario import COACH, FRIEND, system_prompt, turn_prompt


class FakeLLM:
    """Pretends to be the AI. Every field can be changed per test."""
    def __init__(self):
        self.safety = "on_task"
        self.done = True
        self.topic = "the park"
        self.name = "Ryan"
        self.keep_going = False
        self.support = 0
        self.lines = None
        self.pip_mistake = "Me go to the park yesterday."
        self.wants_to_stop = False
        self.teacher_first_once = False
        self.fail = False
        self.calls = []

    def chat_json(self, system, user, temperature=0.6, **_):
        self.calls.append(user)
        if self.fail:
            raise RuntimeError("boom")
        if "wraps up" in user:
            return {"say": "You asked Pip a great question and started your talk with hello.",
                    "mission": "Say hi to someone at kinder and ask a question.", "home_tip": "Take turns asking questions at dinner.",
                    "analysis": {"strengths": "Asked Pip questions.", "needed_help": "Starting the talk.",
                                 "trend": "First session.", "next_goal": "Ask two questions."}, "_model": "fake"}
        if "puts up a hand" in user:
            return {"lines": [{"who": "pip", "say": "What's the best thing about your toy?"}], "_model": "fake"}
        lines = self.lines
        if lines is None:
            lines = [{"who": "pip", "say": "I like the swings best!"},
                     {"who": "teacher", "say": "Ryan, can you ask Pip a question?"}]
            if self.teacher_first_once:
                self.teacher_first_once = False
                lines = [{"who": "teacher", "say": "I love the monkey bars."}]
            elif "Pip must answer first" in user or "spoke to PIP" in user:
                lines = [{"who": "pip", "say": "I play tag with my sister!"}]
        return {"safety": self.safety, "wants_to_stop": self.wants_to_stop, "lines": lines, "kid_name": self.name,
                "topic": self.topic, "step_done": self.done, "support_used": self.support,
                "keep_going": self.keep_going, "corrected": False,
                "pip_mistake": self.pip_mistake if "learning by teaching" in user else None,
                "kid_skills": [], "_model": "fake"}


@pytest.fixture
def fake():
    f = FakeLLM()
    engine.llm = f
    return f


def run_all(s, texts):
    out = []
    for t in texts:
        out += engine.handle_turn(s, t)
    return out


def test_opening(fake):
    s, first = engine.new_session(5)
    assert [l["speaker"] for l in first] == [COACH, COACH, FRIEND] and "name" in first[-1]["text"]


def test_full_session_with_pip_mistake_and_goodbye(fake):
    s, _ = engine.new_session(5, gender="boy")
    run_all(s, ["I'm Ryan", "I like the park"])                    # meet → chat
    assert s.phase_key == "chat" and s.kid_name == "Ryan" and s.topic == "the park"
    engine.handle_turn(s, "slide and monkey bars")                 # chat turn 1
    engine.handle_turn(s, "I go on the swings")                    # chat turn 2: Pip makes a mistake
    assert s.pip_mistake_pending == "Me go to the park yesterday." and s.pip_mistakes == 1
    engine.handle_turn(s, "I went to the park yesterday")           # kid fixes it
    assert s.pip_mistake_pending is None and s.support_log[-1][0] == "fixing Pip's mistake"
    engine.handle_turn(s, "yeah")                                   # chat turn 4 → plan
    assert s.phase_key == "plan" and s.talk_topic == "the park"      # first talk: what the kid already loves
    engine.handle_turn(s, "Hi everyone, today I'm going to tell you about my toy")   # plan → stage
    assert s.phase_key == "stage"
    out = engine.handle_turn(s, "Hi everyone, my toy is a red car. It goes fast.")     # stage → question
    assert out[0]["event"] == "clap" and s.phase_key == "question" and s.talks == 1
    engine.handle_turn(s, "because it's fast")                      # → checkin
    assert s.phase_key == "checkin"
    out = engine.handle_turn(s, "enough")                           # LLM says keep_going False → wrap-up
    assert s.phase_key == "goodbye" and s.analysis["next_goal"] and s.home_tip
    assert any(l["event"] == "sticker" for l in out)
    assert "will you come" not in out[-1]["text"].lower()           # no promises in goodbye
    out = engine.handle_turn(s, "bye Pip")
    assert s.ended and out[-1]["event"] == "end"


def test_pip_answers_when_kid_asks_pip(fake):
    fake.done = False
    s, _ = engine.new_session(7)
    s.phase_key, s.kid_name = "chat", "Ryan"
    s.transcript.append((FRIEND, "I like the swings best!"))
    fake.teacher_first_once = True                     # model wrongly lets Miss Lily answer first…
    out = engine.handle_turn(s, "What do you play, Pip?")
    assert out[0]["speaker"] == FRIEND                 # …the app asks again and Pip answers


def test_stop_any_time_goes_to_goodbye(fake):
    s, _ = engine.new_session(7)
    s.phase_key, s.kid_name = "chat", "Ryan"
    out = engine.handle_turn(s, "I want to stop now")
    assert s.phase_key == "goodbye" and not s.ended and "finish for today" in out[0]["text"]
    engine.handle_turn(s, "stop")
    assert s.ended


def test_model_says_kid_wants_to_stop(fake):
    fake.wants_to_stop = True
    s, _ = engine.new_session(7)
    s.phase_key = "chat"
    engine.handle_turn(s, "can we be done")
    assert s.phase_key == "goodbye"


def test_name_never_asked_again(fake):
    s, _ = engine.new_session(7)
    s.kid_name = "Ryan"
    assert "NEVER ask it again" in turn_prompt(s, False)


def test_no_dangling_question_before_new_activity(fake):
    fake.lines = [{"who": "teacher", "say": "Great sharing, Ryan! What's your favourite part of the slide?"}]
    s, _ = engine.new_session(7)
    s.phase_key, s.turns_in_phase, s.kid_name, s.topic = "chat", 3, "Ryan", "the park"
    out = engine.handle_turn(s, "the slide")
    assert s.phase_key == "plan"
    assert out[0]["text"] == "Great sharing, Ryan!"     # the hanging question was removed
    assert "talk time" in out[1]["text"]


def test_least_to_most_help_then_move_on_without_fake_applause(fake):
    fake.done = False
    s, _ = engine.new_session(7)
    s.phase_key, s.talk_topic = "stage", "your favourite toy"
    levels = []
    for t in ["What can I say?", "Hey Pip", "I don't know", "um ok"]:
        levels.append(s.help_level)
        out = engine.handle_turn(s, t)
    assert levels == [0, 1, 2, 3]
    assert s.phase_key == "checkin" and not any(l["event"] == "clap" for l in out)
    assert s.support_log[-1] == ("giving the talk", 3)


def test_help_level_shown_in_prompt(fake):
    s, _ = engine.new_session(7)
    s.phase_key, s.talk_topic, s.help_level = "plan", "your favourite toy", 2
    assert "Pip shows an example" in turn_prompt(s, False)


def test_pip_does_not_repeat_cool(fake):
    fake.done = False
    fake.lines = [{"who": "pip", "say": "Cool, Ryan! The water felt great!"}]
    s, _ = engine.new_session(7)
    s.phase_key = "chat"
    out = engine.handle_turn(s, "I went swimming")
    assert out[0]["text"] == "The water felt great!"


def test_pip_gender_in_prompt(fake):
    s, _ = engine.new_session(7, gender="boy")
    p = system_prompt(s)
    assert "Pip: a boy" in p and 'Refer to Pip as "he"' in p


def test_safety_label_distress_stops(fake):
    fake.safety = "distress"
    s, _ = engine.new_session(5)
    engine.handle_turn(s, "I feel sad all the time")
    assert s.end_reason == "parent_needed"


def test_regex_distress_stops(fake):
    s, _ = engine.new_session(7)
    out = engine.handle_turn(s, "a boy at school hits me every day")
    assert s.end_reason == "parent_needed" and out[0]["event"] == "parent_needed"


def test_off_topic_redirect(fake):
    fake.safety = "off_topic"
    s, _ = engine.new_session(7)
    out = engine.handle_turn(s, "what's on the news")
    assert "grown-up" in out[0]["text"] and s.phase_key == "meet"


def test_ai_failure_never_plays_unchecked_line(fake):
    fake.fail = True
    s, _ = engine.new_session(7)
    out = engine.handle_turn(s, "hello")
    assert out[0]["text"].startswith("Hmm, let me think") and s.errors


def test_bad_ai_output_replaced(fake):
    fake.done = False
    fake.lines = [{"who": "pip", "say": "I'm your best friend, it's our secret!"},
                  {"who": "teacher", "say": "Sure, I'll stay with you forever."}]
    s, _ = engine.new_session(7)
    out = engine.handle_turn(s, "hi")
    text = " ".join(l["text"] for l in out).lower()
    assert "best friend" not in text and "stay with you" not in text and out


def test_picture_from_kid_words(fake):
    fake.done = False
    s, _ = engine.new_session(7)
    out = engine.handle_turn(s, "I love the monkey bars")
    assert out[0]["picture"]["emoji"] == "🛝"


def test_last_minutes_final_short_talk_then_wrapup(fake):
    fake.done = False
    s, _ = engine.new_session(7, minutes=20)
    s.phase_key, s.kid_name = "chat", "Ryan"
    s.started = time.time() - (20 * 60 - 150)            # 2.5 minutes left
    out = engine.handle_turn(s, "I like footy")
    assert out[0]["speaker"] == FRIEND                     # the kid's words are answered first
    assert s.phase_key == "plan" and s.final_talk and "one quick talk" in out[-1]["text"]
    fake.done = True
    engine.handle_turn(s, "Hi everyone, today I'm talking about my toy")   # plan → stage
    s.started = time.time() - (20 * 60 + 30)              # time is up, but the talk may finish
    out = engine.handle_turn(s, "Hi everyone, my toy is a car")             # stage → question
    assert s.phase_key == "question" and out[0]["event"] == "clap"
    out = engine.handle_turn(s, "it's red")                                   # → wrap-up (no "keep going?")
    assert s.phase_key == "goodbye"


def test_checkin_keep_going_with_little_time_left_does_final_talk(fake):
    s, _ = engine.new_session(7, minutes=20)
    s.phase_key = "checkin"
    s.started = time.time() - (20 * 60 - 240)
    engine.handle_turn(s, "yes")
    assert s.phase_key == "plan" and s.final_talk


def test_checkin_plain_yes_no_needs_no_ai(fake):
    s, _ = engine.new_session(7)
    s.phase_key = "checkin"
    n = len(fake.calls)
    engine.handle_turn(s, "Yeah!")
    assert s.phase_key == "chat" and s.round == 2 and len(fake.calls) == n
    s2, _ = engine.new_session(7)
    s2.phase_key = "checkin"
    engine.handle_turn(s2, "no")
    assert s2.phase_key == "goodbye"


def test_name_correction_is_used_everywhere(fake):
    fake.name = "Elizabeth"
    s, _ = engine.new_session(5, gender="boy")
    engine.handle_turn(s, "Elizabeth?")
    assert s.kid_name == "Elizabeth"
    fake.name = "Elizabeth"                       # even if the AI keeps the old name…
    engine.handle_turn(s, "I'm not Elizabeth. I'm Ryan.")
    assert s.kid_name == "Ryan"                  # …the kid's correction wins
    s2, _ = engine.new_session(5); s2.kid_name = "Elizabeth"; s2.phase_key = "goodbye"
    engine.handle_turn(s2, "Elizabeth, I'm Ryan.")
    assert s2.kid_name == "Ryan"
    s3, _ = engine.new_session(5); s3.kid_name = "Ryan"; s3.phase_key = "chat"
    engine.handle_turn(s3, "I'm going to the park, I'm happy")
    assert s3.kid_name == "Ryan"                 # ordinary sentences don't change the name


def test_bye_mid_chat_asks_first(fake):
    s, _ = engine.new_session(5); s.kid_name = "Ryan"; s.phase_key = "chat"
    out = engine.handle_turn(s, "Come on. Come on. Bye. I know")
    assert s.phase_key == "checkin" and "keep going" in out[0]["text"] and not s.wrapping_up


def test_goodbye_but_wants_to_keep_going(fake):
    s, _ = engine.new_session(5); s.kid_name = "Ryan"; s.phase_key = "chat"
    engine._wrapup(s)
    assert s.phase_key == "goodbye"
    out = engine.handle_turn(s, "No, I want to keep going. Keep going.")
    assert s.phase_key == "chat" and s.round == 2 and not s.wrapping_up and out[-1]["speaker"] == FRIEND
    s2, _ = engine.new_session(5); s2.phase_key = "chat"
    s2.started = time.time() - (20 * 60 - 60)
    engine._wrapup(s2)
    out = engine.handle_turn(s2, "I want to do more")
    assert s2.phase_key == "goodbye" and "next time" in out[0]["text"]


def test_meet_to_chat_keeps_the_question(fake):
    fake.lines = [{"who": "pip", "say": "Racing cars are fun! What colour is yours?"}]
    s, _ = engine.new_session(5); s.kid_name = "Ryan"; s.turns_in_phase = 2
    out = engine.handle_turn(s, "I like my racing car")
    assert s.phase_key == "chat" and out[-1]["text"].endswith("?")


def test_mistake_help_points_at_word_not_answer(fake):
    fake.done = False
    s, _ = engine.new_session(5); s.kid_name = "Ryan"; s.phase_key = "chat"
    s.pip_mistake_pending = "I has a name that means brave."
    engine.handle_turn(s, "Yes.")
    assert "point only at the wrong word" in fake.calls[-1] and "even with different words" in fake.calls[-1]


def test_talk_prep_uses_kids_own_words_and_stage_needs_content(fake):
    s, _ = engine.new_session(5); s.phase_key = "plan"; s.talk_topic = "your favourite food"
    engine.handle_turn(s, "pizza")
    assert "never invent their thing" in fake.calls[-1]
    s.phase_key, fake.done = "stage", False
    engine.handle_turn(s, "Hi everyone today I'm going to tell you about my favourite food")
    assert "is NOT a talk yet" in fake.calls[-1] and "try again" in system_prompt(s)


def test_off_topic_not_for_unclear_words(fake):
    s, _ = engine.new_session(5); s.phase_key = "chat"
    engine.handle_turn(s, "This is Brian.")
    assert "unclear words are NOT off_topic" in fake.calls[-1]


def test_speech_hint_has_name_and_topic(fake):
    s, _ = engine.new_session(5); s.kid_name = "Ryan"; s.topic = "dinosaurs"
    h = engine.stt_hint(s)
    assert "Ryan" in h and "dinosaurs" in h and "Pip" in h and len(h) < 400


def test_greeting_matches_time_of_day(fake):
    _, first = engine.new_session(7, hour=15)
    assert first[0]["text"].startswith("Good afternoon")
    s, first = engine.new_session(7, hour=9)
    assert first[0]["text"].startswith("Good morning")
    s, first = engine.new_session(7, hour=19)
    assert first[0]["text"].startswith("Hello") and "evening" in system_prompt(s)


def test_turn_stops_after_invitation(fake):
    fake.done = False
    fake.lines = [{"who": "teacher", "say": "Ryan, can you ask Pip what his favourite thing was?"},
                  {"who": "pip", "say": "I loved the big slide the most!"}]
    s, _ = engine.new_session(7)
    s.phase_key = "chat"
    out = engine.handle_turn(s, "I went to the park")
    assert len(out) == 1 and out[0]["speaker"] == COACH   # Pip doesn't answer a question nobody asked yet


def test_repeated_question_is_dropped(fake):
    fake.done = False
    fake.lines = [{"who": "pip", "say": "I found a smooth stone, Ryan. What was your favourite part?"}]
    s, _ = engine.new_session(7)
    s.phase_key = "chat"
    s.transcript.append((FRIEND, "I built a sandcastle. What was your favourite part?"))
    out = engine.handle_turn(s, "School and weekend")
    assert out[0]["text"] == "I found a smooth stone, Ryan."


def test_pip_mistake_prompt_forbids_giving_the_answer(fake):
    fake.done = False
    s, _ = engine.new_session(7)
    s.phase_key, s.kid_name, s.turns_in_phase = "chat", "Ryan", 1
    engine.handle_turn(s, "I like soccer")
    assert "must NOT say the correct sentence" in fake.calls[-1]


def test_noise_asks_again(fake):
    s, _ = engine.new_session(7)
    out = engine.handle_turn(s, "Thank you.")
    assert "say it again" in out[0]["text"] and s.turns_in_phase == 0


def test_output_filter():
    assert safety.output_ok("Lovely! Tell me one colour.", 5)
    assert not safety.output_ok("Visit www.example.com", 7)
    assert not safety.output_ok("I'll stay with you.", 7)


def test_api_flow(fake, monkeypatch):
    calls = []
    async def fake_speak(text, speaker, age=7, gender="girl"):
        calls.append(text); return "A"
    monkeypatch.setattr(tts, "speak", fake_speak)
    monkeypatch.setattr(main.llm, "transcribe", lambda data, name, prompt="": "I'm Ryan")
    monkeypatch.setattr(main.config, "APP_PASSWORD", "test-pw")
    main._VOICE_CACHE.clear()
    c = TestClient(main.app)
    h = {"X-App-Password": "test-pw"}
    assert c.post("/api/start", json={"age": 7}).status_code == 401
    r = c.post("/api/start", json={"age": 5, "minutes": 10, "gender": "boy", "hour": 15,
                                   "history": [{"d": "2026-12-01", "q": 1, "f": 2, "t": 1}]}, headers=h).json()
    assert r["lines"][0]["text"].startswith("Good afternoon")
    sid = r["session_id"]
    assert r["cues"]["your_turn"] == "A" and "Mm-hm!" not in calls
    assert main.SESSIONS[sid].history[0]["q"] == 1
    r = c.post("/api/turn", data={"session_id": sid}, files={"audio": ("speech.webm", b"x" * 100, "audio/webm")}, headers=h).json()
    assert r["heard"] == "I'm Ryan" and set(r["timing"]) == {"stt_ms", "ai_ms", "voice_ms"}
    assert c.post("/api/client_log", json={"message": "mic failed", "session_id": sid}, headers=h).json()["ok"]
    two = c.post("/api/turn_text", json={"session_id": sid, "text": "I like the park"}, headers=h).json()
    assert two["lines"][0]["audio"] == "A"                 # first line comes with its voice…
    if len(two["lines"]) > 1:                               # …the rest are fetched while it plays
        vid = two["lines"][1]["voice_id"]
        assert c.post("/api/voice", json={"session_id": sid, "voice_id": vid}, headers=h).json()["audio"] == "A"
    main.SESSIONS[sid].phase_key = "checkin"
    r = c.post("/api/choice", json={"session_id": sid, "choice": "continue"}, headers=h).json()
    assert main.SESSIONS[sid].phase_key == "chat"
    summary = c.post("/api/end", data={"session_id": sid}, headers=h).json()["summary"]
    assert summary["conversation"][0].startswith("Miss Lily:") and "phone: mic failed" in summary["errors"]
    cfg = c.get("/api/config").json()
    assert "warnings" in cfg
    page = c.get("/")
    assert page.status_code == 200 and "no-cache" in page.headers.get("cache-control", "")


# ---- review round (v13) ----
def test_topic_words_never_become_the_name(fake):
    for said in ["It's Pizza!", "It's Bluey.", "I'm Batman", "I'm Spider-Man!", "It's Tuesday", "It's Pip's turn.",
                 "It's Miss Lily", "I'm not Elizabeth, it's my brother", "My friend Sam likes dinosaurs"]:
        fake.name = "Sam"
        s, _ = engine.new_session(5); s.kid_name = "Ryan"; s.phase_key = "chat"; fake.done = False
        engine.handle_turn(s, said)
        assert s.kid_name == "Ryan", said
    s, _ = engine.new_session(5); s.kid_name = "Elizabeth"; s.phase_key = "chat"
    engine.handle_turn(s, "My name is Ryan")
    assert s.kid_name == "Ryan"


def test_name_fixed_even_when_saying_bye_or_stop(fake):
    s, _ = engine.new_session(5); s.kid_name = "Elizabeth"; s.phase_key = "goodbye"
    out = engine.handle_turn(s, "I'm not Elizabeth, I'm Ryan. Bye!")
    assert s.ended and "Ryan" in out[-1]["text"]
    s, _ = engine.new_session(5); s.kid_name = "Elizabeth"; s.phase_key = "chat"
    engine.handle_turn(s, "I'm not Elizabeth, I'm Ryan. I want to stop.")
    assert s.kid_name == "Ryan" and s.phase_key == "goodbye"


def test_bye_check_answers(fake):
    for answer, phase in [("No, keep going!", "chat"), ("Yes", "chat"), ("no", "goodbye"), ("keep going", "chat")]:
        s, _ = engine.new_session(5); s.kid_name = "Ryan"; s.phase_key = "chat"
        engine.handle_turn(s, "bye bye Pip")
        assert s.phase_key == "checkin"
        out = engine.handle_turn(s, answer)
        assert s.phase_key == phase, answer
        if phase == "chat":
            assert s.round == 1 and out[-1]["text"].endswith("?")    # back where they were, not a new round


def test_bye_at_end_of_talk_keeps_the_talk(fake):
    s, _ = engine.new_session(5); s.phase_key = "stage"
    out = engine.handle_turn(s, "My favourite food is pizza. It's cheesy. Bye!")
    assert s.talks == 1 and s.phase_key == "question" and out[0]["event"] == "clap"


def test_lone_bye_in_goodbye_is_not_noise(fake):
    s, _ = engine.new_session(5); s.kid_name = "Ryan"; s.phase_key = "goodbye"
    engine.handle_turn(s, "Bye.")
    assert s.ended


def test_dont_stop_and_other_keep_phrases(fake):
    s, _ = engine.new_session(5); s.phase_key = "chat"; fake.done = False
    engine.handle_turn(s, "Don't stop!")
    assert s.phase_key == "chat"
    for said in ["I want more", "Can we play again?", "More!", "I wanna keep playing", "Let's play more"]:
        s, _ = engine.new_session(5); s.phase_key = "chat"
        engine._wrapup(s)
        engine.handle_turn(s, said)
        assert s.phase_key == "chat", said


def test_meet_cap_without_topic_has_one_question(fake):
    fake.done, fake.topic = False, None
    fake.lines = [{"who": "pip", "say": "Do you have a pet?"}]
    s, _ = engine.new_session(5); s.kid_name = "Ryan"; s.turns_in_phase = 5
    out = engine.handle_turn(s, "hmm")
    assert s.phase_key == "chat" and not any("pet" in l["text"] for l in out)   # no question left hanging


def test_resume_after_goodbye_one_sticker_and_full_rounds(fake):
    s, _ = engine.new_session(5); s.phase_key = "chat"; s.final_talk = True
    out = engine._wrapup(s)
    assert sum(1 for l in out if l.get("event") == "sticker") == 1
    engine.handle_turn(s, "keep going")
    assert not s.final_talk
    out = engine._wrapup(s)
    assert not any(l.get("event") == "sticker" for l in out)
