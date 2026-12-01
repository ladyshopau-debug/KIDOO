"""Offline tests: the Groq and TTS calls are replaced by fakes."""
import os
os.environ["APP_PASSWORD"] = "test-pw"

import pytest
from fastapi.testclient import TestClient

from app import engine, main, safety, tts
from app.scenario import max_turns


class FakeLLM:
    def __init__(self):
        self.category = "on_task"
        self.lines = [{"who": "pip", "say": "Cool name, Archie! Do you go to kinder or school?"}]
        self.done = True
        self.topic = "dinosaurs"
        self.name = "Archie"
        self.say = "Love that start. What's one cool thing you'll tell them?"
        self.advance = True
        self.gave_talk = True

    def chat_json(self, system, user, temperature=0.6, fast=False):
        if "Label the child's words" in system:
            return {"category": self.category}
        if "sitting in the audience" in user:
            return {"say": "Whoa, that was so cool! Which dinosaur was the fastest?"}
        if "wrap up" in user:
            return {"say": "You asked Pip a question and your talk started strong.",
                    "mission": "Say hi to someone at kinder and tell them about dinosaurs."}
        if "saying goodbye" in user:
            return {"lines": [{"who": "pip", "say": "I like the swings best! Can you say bye?"}], "_model": "fake"}
        if "PHASE:" in user:
            return {"lines": self.lines, "phase_done": self.done, "topic": self.topic, "kid_name": self.name}
        return {"say": self.say, "advance": self.advance, "gave_talk": self.gave_talk, "_model": "fake"}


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


def test_opening_hoot_then_pip_asks_name(fake):
    s, first = engine.new_session(5)
    assert [l["speaker"] for l in first] == ["coach", "friend"]
    assert "name" in first[-1]["text"]


def test_full_flow_age5(fake):
    s, _ = engine.new_session(5)
    run_all(s, ["I'm Archie", "kinder", "dinosaurs"])          # meet: min 3 turns, then topic chosen
    assert s.phase.key == "explore" and s.kid_name == "Archie" and s.topic == "dinosaurs"
    run_all(s, ["T. rex", "it eats meat", "big teeth", "yeah", "cool"])   # explore: min 5
    assert s.phase.key == "plan"
    assert any(t.startswith("Archie, you know heaps about dinosaurs") for sp, t in s.transcript)
    lines = run_all(s, ["Hi everyone today I'm talking about dinosaurs",
                        "Hi everyone, T. rex had big teeth", "the T. rex"])
    assert s.phase.key == "goodbye" and not s.ended      # never ends before the kid says bye
    assert "Bye Archie" in lines[-1]["text"]
    more = engine.handle_turn(s, "which one do you like?")
    assert not s.ended and more[0]["speaker"] == "friend"
    lines += engine.handle_turn(s, "bye bye Pip")
    assert s.ended and s.end_reason == "finished"
    assert any(l["event"] == "clap" for l in lines)
    assert lines[-1]["event"] == "end" and s.mission


def test_lines_are_short_and_max_two(fake):
    fake.lines = [{"who": "hoot", "say": "One."}, {"who": "pip", "say": "Two?"}, {"who": "pip", "say": "Three!"}]
    fake.done = False
    s, _ = engine.new_session(5)
    out = engine.handle_turn(s, "Archie")
    assert len(out) == 2


def test_meet_does_not_end_without_topic(fake):
    fake.topic = None
    s, _ = engine.new_session(7)
    run_all(s, ["Archie", "school", "footy"])
    assert s.phase.key == "meet"


def test_meet_cap_moves_on_and_asks_for_topic(fake):
    fake.topic, fake.done = None, False
    s, _ = engine.new_session(7)
    out = run_all(s, ["Archie", "school", "yes", "no", "ok", "hmm"])
    assert s.phase.key == "explore" and "ask Hoot" in out[-1]["text"]


def test_name_is_cleaned(fake):
    fake.name = "archie smith!!"
    s, _ = engine.new_session(7)
    engine.handle_turn(s, "I'm Archie Smith")
    assert s.kid_name == "Archie"


def test_playful_fear_is_not_distress(fake):
    s, _ = engine.new_session(5)
    engine.handle_turn(s, "I'm scared of the T. rex because it has big teeth")
    assert not s.ended


def test_distress_stops_session(fake):
    s, _ = engine.new_session(7)
    out = engine.handle_turn(s, "a boy at school hits me every day")
    assert s.ended and s.end_reason == "parent_needed"
    assert out[0]["event"] == "parent_needed"


def test_classifier_distress_stops(fake):
    fake.category = "distress"
    s, _ = engine.new_session(5)
    engine.handle_turn(s, "I feel sad all the time")
    assert s.end_reason == "parent_needed"


def test_off_topic_redirects_and_stays(fake):
    fake.category = "off_topic"
    s, _ = engine.new_session(7)
    out = engine.handle_turn(s, "what's on the news")
    assert "grown-up" in out[0]["text"] and s.phase.key == "meet"


def test_bad_ai_output_replaced(fake):
    fake.done = False
    fake.lines = [{"who": "pip", "say": "I'm your best friend, it's our secret!"},
                  {"who": "hoot", "say": "Don't tell your mum about our secret."}]
    s, _ = engine.new_session(7)
    out = engine.handle_turn(s, "hi")
    text = " ".join(l["text"] for l in out).lower()
    assert "best friend" not in text and "secret" not in text


def test_noise_asks_again(fake):
    s, _ = engine.new_session(7)
    out = engine.handle_turn(s, "Thank you.")
    assert "catch that" in out[0]["text"] and s.turns_in_phase == 0


def test_llm_failure_uses_fallback():
    class Broken:
        def chat_json(self, *a, **k): raise RuntimeError("rate limited")
    engine.llm = Broken()
    s, _ = engine.new_session(7)
    out = engine.handle_turn(s, "dinosaurs")
    assert out and out[0]["text"]


def test_output_filter():
    assert safety.output_ok("Lovely! Tell me one colour.", 5)
    assert not safety.output_ok("Visit www.example.com", 7)
    assert not safety.output_ok("سلام دوست من", 7)
    assert safety.output_ok("T. rex lived about 66 million years ago, and it was enormous. What else do you know?", 5)


def test_long_reply_is_trimmed_not_replaced(fake):
    fake.done = False
    fake.lines = [{"who": "pip", "say": "Whoa, dinosaurs! " + "T. rex had huge teeth and a massive bite. " * 8}]
    s, _ = engine.new_session(5)
    out = engine.handle_turn(s, "dinosaurs")
    assert out[0]["text"].startswith("Whoa, dinosaurs!")


def test_api_flow_text_mode_and_transcript(fake, monkeypatch):
    async def fake_speak(text, speaker, age=7): return "AAAA"
    monkeypatch.setattr(tts, "speak", fake_speak)
    monkeypatch.setattr(main.llm, "transcribe", lambda data, name: "I love dinosaurs")
    monkeypatch.setattr(main.config, "APP_PASSWORD", "test-pw")
    c = TestClient(main.app)
    h = {"X-App-Password": "test-pw"}
    assert c.post("/api/start", json={"age": 7}).status_code == 401
    sid = c.post("/api/start", json={"age": 7}, headers=h).json()["session_id"]
    r = c.post("/api/turn", data={"session_id": sid}, files={"audio": ("speech.webm", b"x" * 100, "audio/webm")}, headers=h)
    assert r.status_code == 200 and r.json()["heard"] == "I love dinosaurs"
    r = c.post("/api/turn_text", json={"session_id": sid, "text": "T. rex"}, headers=h)
    assert r.status_code == 200
    conv = c.post("/api/end", data={"session_id": sid}, headers=h).json()["summary"]["conversation"]
    assert conv[0].startswith("Hoot:") and conv[1].startswith("Pip:") and "Kid: T. rex" in conv
    page = c.get("/")
    assert page.status_code == 200 and "no-cache" in page.headers.get("cache-control", "")


def test_stage_does_not_pretend(fake):
    fake.gave_talk = False
    s, _ = engine.new_session(7)
    s.phase_index = 3   # stage
    out = engine.handle_turn(s, "What can I say?")
    assert s.phase.key == "stage" and not any(l["event"] == "clap" for l in out)
    run_all(s, ["um", "I don't know"])
    assert s.phase.key == "question"   # after 3 gentle tries, moves on


def test_goodbye_ends_after_cap(fake):
    s, _ = engine.new_session(7)
    s.phase_index = 6   # goodbye
    run_all(s, ["what?", "more", "again"])
    assert s.ended
