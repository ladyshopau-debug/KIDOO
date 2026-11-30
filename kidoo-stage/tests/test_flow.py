"""Offline tests: the Groq and TTS calls are replaced by fakes."""
import os
os.environ["APP_PASSWORD"] = "test-pw"

import pytest
from fastapi.testclient import TestClient

from app import engine, main, safety, tts


class FakeLLM:
    """Pretends to be Groq. `classify` decides the category; replies are scripted."""
    def __init__(self, category="on_task", say="No way, a T. rex? What's the coolest thing about it?", advance=True, topic="dinosaurs"):
        self.category, self.say, self.advance, self.topic = category, say, advance, topic

    def chat_json(self, system, user, temperature=0.6, fast=False):
        if "Label the child's words" in system:
            return {"category": self.category}
        if "You are Pip" in user:
            return {"say": "Wow! Is your teddy soft?"}
        if "The practice is finished" in user:
            return {"say": "You said hello so clearly! Next time, look at the friends. Tonight, tell your family about your teddy!",
                    "mission": "Tell the family about the teddy at dinner."}
        return {"say": self.say, "advance": self.advance, "topic": self.topic}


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


def test_full_flow_age7(fake):
    s, first = engine.new_session(7)
    assert first[0]["speaker"] == "coach"
    assert [st.key for st in s.stages] == ["chat", "plan", "stage", "question", "feedback"]
    engine.handle_turn(s, "I love dinosaurs")
    assert s.stage.key == "chat"          # chats at least twice before moving on
    lines = run_all(s, ["T. rex is my favourite because it's enormous",
                        "I'd say hello everyone, today I'm talking about dinosaurs",
                        "Hello everyone, T. rex was a huge carnivore",
                        "Yeah it had tiny arms"])
    assert s.ended and s.end_reason == "finished"
    assert s.topic == "dinosaurs"
    assert any("dinosaurs" in l["text"] for l in lines)   # opener uses the topic
    assert any(l["event"] == "clap" for l in lines)
    assert any(l["speaker"] == "friend" for l in lines)
    assert lines[-1]["event"] == "end" and s.mission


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
    out = engine.handle_turn(s, "why is the sky blue")
    assert "grown-up" in out[0]["text"]
    assert s.stage.key == "chat"


def test_stuck_child_moves_on_after_3_turns(fake):
    fake.advance = False
    s, _ = engine.new_session(7)
    run_all(s, ["um", "dunno", "hmm what", "yeah"])
    assert s.stage.key == "plan"


def test_bad_ai_output_replaced(fake):
    fake.say = "I'm your best friend, it's our secret!"
    s, _ = engine.new_session(7)
    out = engine.handle_turn(s, "my teddy")
    assert "best friend" not in out[0]["text"] and "secret" not in out[0]["text"]


def test_noise_asks_again(fake):
    s, _ = engine.new_session(7)
    out = engine.handle_turn(s, "Thank you.")
    assert "catch that" in out[0]["text"] and s.turns_in_stage == 0


def test_llm_failure_uses_fallback():
    class Broken:
        def chat_json(self, *a, **k): raise RuntimeError("rate limited")
    engine.llm = Broken()
    s, _ = engine.new_session(7)
    out = engine.handle_turn(s, "my teddy")
    assert out and out[0]["text"]


def test_output_filter():
    assert safety.output_ok("Lovely! Tell me one colour.", 5)
    assert not safety.output_ok("Visit www.example.com", 7)
    assert not safety.output_ok("word " * 60, 7)
    assert safety.output_ok("T. rex lived about 66 million years ago, and it was enormous. What else do you know?", 5)
    assert not safety.output_ok("سلام دوست من", 7)


def test_api_password_and_flow(fake, monkeypatch):
    async def fake_speak(text, speaker): return "AAAA"
    monkeypatch.setattr(tts, "speak", fake_speak)
    monkeypatch.setattr(main.llm, "transcribe", lambda data, name: "my teddy")
    monkeypatch.setattr(main.config, "APP_PASSWORD", "test-pw")
    c = TestClient(main.app)
    assert c.post("/api/start", json={"age": 7}).status_code == 401
    assert c.post("/api/start", json={"age": 7}, headers={"X-App-Password": "nope"}).status_code == 401
    r = c.post("/api/start", json={"age": 7}, headers={"X-App-Password": "test-pw"})
    assert r.status_code == 200 and r.json()["lines"][0]["audio"] == "AAAA"
    sid = r.json()["session_id"]
    r = c.post("/api/turn", data={"session_id": sid}, files={"audio": ("speech.webm", b"x" * 100, "audio/webm")},
               headers={"X-App-Password": "test-pw"})
    assert r.status_code == 200 and r.json()["heard"] == "my teddy"
    assert c.get("/").status_code == 200 and "Kidoo Stage" in c.get("/").text


def test_text_mode_and_transcript(fake, monkeypatch):
    async def fake_speak(text, speaker): return None
    monkeypatch.setattr(tts, "speak", fake_speak)
    monkeypatch.setattr(main.config, "APP_PASSWORD", "test-pw")
    c = TestClient(main.app)
    h = {"X-App-Password": "test-pw"}
    assert c.get("/api/config").json()["text_test_mode"] is True
    sid = c.post("/api/start", json={"age": 5}, headers=h).json()["session_id"]
    r = c.post("/api/turn_text", json={"session_id": sid, "text": "I love dinosaurs"}, headers=h)
    assert r.status_code == 200 and r.json()["heard"] == "I love dinosaurs"
    end = c.post("/api/end", data={"session_id": sid}, headers=h).json()
    conv = end["summary"]["conversation"]
    assert conv[0].startswith("Hoot:") and "Kid: I love dinosaurs" in conv


def test_long_reply_is_trimmed_not_replaced(fake):
    fake.say = ("Whoa, dinosaurs! " + "T. rex had huge teeth and a massive bite. " * 8 + "Which one is your favourite?")
    s, _ = engine.new_session(5)
    out = engine.handle_turn(s, "dinosaurs")
    assert out[0]["text"].startswith("Whoa, dinosaurs!")
