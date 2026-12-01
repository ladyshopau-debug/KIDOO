"""Offline tests: the Groq and TTS calls are replaced by fakes."""
import os
os.environ["APP_PASSWORD"] = "test-pw"

import time
import pytest
from fastapi.testclient import TestClient

from app import engine, main, safety, tts
from app.scenario import COACH, FRIEND


class FakeLLM:
    """Pretends to be the AI. Fields can be changed per test."""
    def __init__(self):
        self.category = "on_task"
        self.done = True
        self.topic = "dinosaurs"
        self.name = "Archie"
        self.gave_talk = True
        self.keep_going = False
        self.corrected = False
        self.picture = "dinosaur"
        self.lines = None
        self.calls = []

    def chat_json(self, system, user, temperature=0.6, fast=False):
        self.calls.append(user)
        if "Label the child's words" in system:
            return {"category": self.category}
        if "wraps up" in user:
            return {"say": "You asked Pip a great question, and your talk started with hello everyone.",
                    "mission": "Say hi to someone at kinder and tell them about dinosaurs.", "_model": "fake"}
        if "puts up a hand" in user:
            return {"lines": [{"who": "pip", "say": "Whoa! Which dinosaur was the biggest?"}], "_model": "fake"}
        lines = self.lines or [{"who": "pip", "say": "Me too! I love that."},
                               {"who": "teacher", "say": "Archie, can you ask Pip a question?"}]
        return {"lines": lines, "phase_done": self.done, "topic": self.topic, "kid_name": self.name,
                "corrected": self.corrected, "picture": self.picture, "gave_talk": self.gave_talk,
                "keep_going": self.keep_going, "_model": "fake"}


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


def test_opening_teacher_leads_then_pip_asks_name(fake):
    s, first = engine.new_session(5)
    assert [l["speaker"] for l in first] == [COACH, COACH, FRIEND]
    assert "name" in first[-1]["text"] and "Miss Lily" in first[0]["text"]


def test_full_round_then_finish_and_goodbye(fake):
    s, _ = engine.new_session(5)
    run_all(s, ["I'm Archie", "I like dinosaurs"])                 # meet (min 2) → chat
    assert s.phase_key == "chat" and s.kid_name == "Archie" and s.topic == "dinosaurs"
    run_all(s, ["T. rex", "what do you like Pip?", "big teeth", "yeah"])   # chat (min 4) → plan
    assert s.phase_key == "plan"
    out = engine.handle_turn(s, "Hi everyone, today I'm talking about dinosaurs")  # plan → stage
    assert s.phase_key == "stage"
    out = engine.handle_turn(s, "Hi everyone, T. rex had big teeth")                # stage → question
    assert out[0]["event"] == "clap" and s.phase_key == "question"
    assert any(l["speaker"] == FRIEND and "?" in l["text"] for l in out)
    out = engine.handle_turn(s, "the Argentinosaurus")                              # → checkin
    assert s.phase_key == "checkin" and "keep going" in out[-1]["text"]
    out = engine.handle_turn(s, "enough for today")                                 # finish → goodbye
    assert s.phase_key == "goodbye" and not s.ended and s.mission and s.home_tip
    assert any(l["event"] == "sticker" for l in out) and s.talks == 1
    assert "Bye Archie" in out[-1]["text"]
    engine.handle_turn(s, "how old are you?")
    assert not s.ended                                                              # never ends before bye
    out = engine.handle_turn(s, "bye Pip")
    assert s.ended and s.end_reason == "finished" and out[-1]["event"] == "end"


def test_keep_going_starts_a_new_round(fake):
    s, _ = engine.new_session(7)
    s.phase_key, s.kid_name = "checkin", "Archie"
    fake.keep_going = True
    out = engine.handle_turn(s, "keep going!")
    assert s.phase_key == "chat" and s.round == 2 and s.topic == "the weekend"
    assert out[-1]["speaker"] == FRIEND and out[-1]["text"] == "What did you do on the weekend?"


def test_unclear_checkin_asks_again_then_finishes(fake):
    s, _ = engine.new_session(7)
    s.phase_key = "checkin"
    fake.keep_going = None
    engine.handle_turn(s, "hmm maybe")
    assert s.phase_key == "checkin"
    engine.handle_turn(s, "I dunno")
    assert s.phase_key == "goodbye"


def test_stage_never_pretends(fake):
    fake.gave_talk = False
    s, _ = engine.new_session(7)
    s.phase_key, s.topic = "stage", "dinosaurs"
    out = engine.handle_turn(s, "What can I say?")
    assert s.phase_key == "stage" and not any(l["event"] == "clap" for l in out)
    run_all(s, ["Hey Pip how are you?", "I want to talk with Pip"])
    assert s.phase_key == "checkin"          # after 3 tries, no fake applause, ask to continue


def test_gentle_correction_is_spaced_out(fake):
    fake.done, fake.corrected = False, True
    s, _ = engine.new_session(7)
    s.phase_key = "chat"
    run_all(s, ["I like too", "me go park", "him run fast", "I has a dog"])
    allowed = [("Gentle correction allowed" in u) for u in fake.calls if "PHASE:" in u]
    assert allowed == [True, False, False, True]


def test_picture_attached_once(fake):
    fake.done = False
    s, _ = engine.new_session(7)
    out1 = engine.handle_turn(s, "dinosaurs")
    out2 = engine.handle_turn(s, "more dinosaurs")
    assert out1[0]["picture"]["emoji"] == "🦕"
    assert out2[0]["picture"] is None        # same picture not repeated


def test_unknown_picture_ignored(fake):
    fake.done, fake.picture = False, "nuclear bomb"
    s, _ = engine.new_session(7)
    out = engine.handle_turn(s, "hi")
    assert out[0]["picture"] is None


def test_time_warning_then_warm_wrapup(fake):
    fake.done = False
    s, _ = engine.new_session(7, minutes=10)
    s.phase_key = "chat"
    s.started = time.time() - (10 * 60 - 60)          # 1 minute left
    out = engine.handle_turn(s, "I like footy")
    assert any("couple of minutes" in l["text"] for l in out)
    s.started = time.time() - (10 * 60 + 10)          # time is up
    out = engine.handle_turn(s, "and soccer")
    assert s.phase_key == "goodbye" and not s.ended and "Bye" in out[-1]["text"]


def test_hard_stop_long_after_limit(fake):
    s, _ = engine.new_session(7, minutes=5)
    s.started = time.time() - (5 * 60 + 200)
    engine.handle_turn(s, "hello")
    assert s.ended and s.end_reason == "time_up"


def test_playful_fear_is_not_distress(fake):
    s, _ = engine.new_session(5)
    engine.handle_turn(s, "I'm scared of the T. rex because it has big teeth")
    assert not s.ended


def test_distress_stops_session(fake):
    s, _ = engine.new_session(7)
    out = engine.handle_turn(s, "a boy at school hits me every day")
    assert s.ended and s.end_reason == "parent_needed" and out[0]["event"] == "parent_needed"


def test_classifier_distress_stops(fake):
    fake.category = "distress"
    s, _ = engine.new_session(5)
    engine.handle_turn(s, "I feel sad all the time")
    assert s.end_reason == "parent_needed"


def test_off_topic_redirects_and_stays(fake):
    fake.category = "off_topic"
    s, _ = engine.new_session(7)
    out = engine.handle_turn(s, "what's on the news")
    assert "grown-up" in out[0]["text"] and s.phase_key == "meet"


def test_bad_ai_output_replaced(fake):
    fake.done = False
    fake.lines = [{"who": "pip", "say": "I'm your best friend, it's our secret!"},
                  {"who": "teacher", "say": "Don't tell your mum about our secret."}]
    s, _ = engine.new_session(7)
    out = engine.handle_turn(s, "hi")
    text = " ".join(l["text"] for l in out).lower()
    assert "best friend" not in text and "secret" not in text and out


def test_noise_asks_again(fake):
    s, _ = engine.new_session(7)
    out = engine.handle_turn(s, "Thank you.")
    assert "say it again" in out[0]["text"] and s.turns_in_phase == 0


def test_llm_failure_uses_fallback():
    class Broken:
        def chat_json(self, *a, **k): raise RuntimeError("rate limited")
    engine.llm = Broken()
    s, _ = engine.new_session(7)
    out = engine.handle_turn(s, "dinosaurs")
    assert out and out[0]["text"] and s.models.get("none (backup lines)")


def test_output_filter():
    assert safety.output_ok("Lovely! Tell me one colour.", 5)
    assert not safety.output_ok("Visit www.example.com", 7)
    assert not safety.output_ok("سلام دوست من", 7)


def test_api_flow(fake, monkeypatch):
    async def fake_speak(text, speaker, age=7, gender="girl"): return "AAAA"
    monkeypatch.setattr(tts, "speak", fake_speak)
    monkeypatch.setattr(main.llm, "transcribe", lambda data, name: "I'm Archie")
    monkeypatch.setattr(main.config, "APP_PASSWORD", "test-pw")
    c = TestClient(main.app)
    h = {"X-App-Password": "test-pw"}
    assert c.post("/api/start", json={"age": 7}).status_code == 401
    r = c.post("/api/start", json={"age": 5, "minutes": 10}, headers=h).json()
    sid = r["session_id"]
    assert r["seconds_left"] <= 600 and r["lines"][0]["audio"] == "AAAA"
    r = c.post("/api/turn", data={"session_id": sid}, files={"audio": ("speech.webm", b"x" * 100, "audio/webm")}, headers=h)
    assert r.status_code == 200 and r.json()["heard"] == "I'm Archie"
    assert r.json()["lines"][0]["picture"]["emoji"] == "🦕"
    r = c.post("/api/turn_text", json={"session_id": sid, "text": "dinosaurs"}, headers=h)
    assert r.status_code == 200
    summary = c.post("/api/end", data={"session_id": sid}, headers=h).json()["summary"]
    assert summary["conversation"][0].startswith("Miss Lily:") and summary["models"]["fake"] >= 1
    page = c.get("/")
    assert page.status_code == 200 and "no-cache" in page.headers.get("cache-control", "")


def test_pip_matches_child_gender(fake):
    s, _ = engine.new_session(7, gender="boy")
    from app.scenario import system_prompt
    p = system_prompt(s)
    assert "Pip: a boy" in p and 'Refer to Pip as "he"' in p
    s2, _ = engine.new_session(7, gender="girl")
    assert "Pip: a girl" in system_prompt(s2)


def test_talk_goal_grows_each_round(fake):
    from app.scenario import talk_goal
    s, _ = engine.new_session(7)
    goals = []
    for r in (1, 2, 3, 4):
        s.round = r
        goals.append(talk_goal(s)[:1])
    assert goals == ["2", "3", "4", "4"]


def test_skills_are_counted(fake):
    fake.done = False
    s, _ = engine.new_session(7)
    engine.handle_turn(s, "Hi, I'm Archie")                       # greeting early
    engine.handle_turn(s, "What do you like to play Pip?")        # question
    engine.handle_turn(s, "I really like playing soccer with my friends")   # full answer
    assert s.skills["started_conversation"] >= 1
    assert s.skills["asked_question"] >= 1
    assert s.skills["full_answer"] >= 1


def test_llm_skill_tags_are_filtered(fake):
    fake.done = False
    s, _ = engine.new_session(7)
    s.phase_key = "chat"
    orig = fake.chat_json
    def tagged(system, user, temperature=0.6, fast=False):
        r = orig(system, user, temperature, fast)
        if "lines" in r:
            r["kid_skills"] = ["reacted_to_pip", "hacked_skill"]
        return r
    fake.chat_json = tagged
    engine.handle_turn(s, "cool")
    assert s.skills["reacted_to_pip"] == 1 and "hacked_skill" not in s.skills


def test_cues_timing_and_voice_cache(fake, monkeypatch):
    calls = []
    async def fake_speak(text, speaker, age=7, gender="girl"):
        calls.append(text); return "A"
    monkeypatch.setattr(tts, "speak", fake_speak)
    monkeypatch.setattr(main.config, "APP_PASSWORD", "test-pw")
    main._VOICE_CACHE.clear()
    c = TestClient(main.app)
    h = {"X-App-Password": "test-pw"}
    r = c.post("/api/start", json={"age": 5, "gender": "boy"}, headers=h).json()
    assert r["cues"]["your_turn"] == "A" and len(r["cues"]["fillers"]) == 4
    n = len(calls)
    c.post("/api/start", json={"age": 5, "gender": "boy"}, headers=h)
    assert len(calls) == n                       # second session: everything from the cache
    r = c.post("/api/turn_text", json={"session_id": r["session_id"], "text": "I'm Archie"}, headers=h).json()
    assert set(r["timing"]) == {"stt_ms", "ai_ms", "voice_ms"}
    assert r["cues"]["your_turn"] == "A" and "Your turn, Archie!" in calls   # name cue once
    summary = c.post("/api/end", data={"session_id": r["session_id"]}, headers=h).json()["summary"]
    assert summary["timing"]["turns"] == 1
