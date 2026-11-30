"""Offline tests: the Groq and TTS calls are replaced by fakes."""
import os
os.environ["APP_PASSWORD"] = "test-pw"

import pytest
from fastapi.testclient import TestClient

from app import engine, main, safety, tts


class FakeLLM:
    """Pretends to be Groq. `classify` decides the category; replies are scripted."""
    def __init__(self, category="on_task", say="Great job!", advance=True, topic="my teddy"):
        self.category, self.say, self.advance, self.topic = category, say, advance, topic

    def chat_json(self, system, user, temperature=0.6):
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
    keys = [st.key for st in s.stages]
    assert keys == ["topic", "what", "look", "why", "stage", "question", "feedback"]
    lines = run_all(s, ["my teddy", "This is my teddy", "He is brown", "I like him because he's soft",
                        "Hello everyone this is my teddy", "Yes he is soft"])
    assert s.ended and s.end_reason == "finished"
    assert s.topic == "my teddy"
    assert any(l["event"] == "clap" for l in lines)
    assert any(l["speaker"] == "friend" for l in lines)
    assert lines[-1]["event"] == "end"
    assert s.mission


def test_age5_skips_look_step(fake):
    s, _ = engine.new_session(5)
    assert "look" not in [st.key for st in s.stages]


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
    assert s.stage.key == "topic"


def test_stuck_child_moves_on_after_3_turns(fake):
    fake.advance = False
    s, _ = engine.new_session(7)
    run_all(s, ["um", "dunno", "hmm what"])
    assert s.stage.key == "what"


def test_bad_ai_output_replaced(fake):
    fake.say = "I'm your best friend, it's our secret!"
    s, _ = engine.new_session(7)
    out = engine.handle_turn(s, "my teddy")
    assert "best friend" not in out[0]["text"] and "secret" not in out[0]["text"]


def test_noise_asks_again(fake):
    s, _ = engine.new_session(7)
    out = engine.handle_turn(s, "Thank you.")
    assert "hear" in out[0]["text"] and s.turns_in_stage == 0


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
    assert not safety.output_ok("word " * 40, 7)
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
