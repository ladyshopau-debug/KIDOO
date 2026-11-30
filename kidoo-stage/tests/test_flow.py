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
        self.pip = "No way, dinosaurs are my favourite too! I like the Stegosaurus."
        self.tip = "Psst, try asking Pip a question back!"
        self.ready = True
        self.topic = "dinosaurs"
        self.say = "Love that opening. What's one cool fact you'd add?"
        self.advance = True

    def chat_json(self, system, user, temperature=0.6, fast=False):
        if "Label the child's words" in system:
            return {"category": self.category}
        if "Write Pip's next line" in user:
            return {"pip_say": self.pip, "hoot_tip": self.tip, "ready": self.ready, "topic": self.topic}
        if "sitting in the audience" in user:
            return {"say": "Whoa, that was so cool! Which dinosaur was the fastest?"}
        if "wrap up" in user:
            return {"say": "You asked Pip a great question and your talk started strong. Next time, look at the crew.",
                    "mission": "Start a chat about dinosaurs with someone at school."}
        return {"say": self.say, "advance": self.advance}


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


def test_opening_has_hoot_then_pip(fake):
    s, first = engine.new_session(7)
    assert [l["speaker"] for l in first] == ["coach", "friend"]


def test_full_flow_age7(fake):
    s, _ = engine.new_session(7)
    assert [st.key for st in s.stages] == ["peer", "plan", "stage", "question", "feedback"]
    peer_lines = run_all(s, ["I like dinosaurs", "T. rex", "it's huge", "what do you like Pip?"])
    assert s.stage.key == "peer"                       # at least 5 turns of chat at age 7
    assert all(l["speaker"] in ("friend", "coach") for l in peer_lines)
    lines = run_all(s, ["yeah they're awesome",       # 5th turn → ready → plan
                        "Hello everyone, I'm going to talk about dinosaurs",
                        "Hello everyone, T. rex was a huge carnivore",
                        "the Velociraptor"])
    assert s.ended and s.end_reason == "finished"
    assert s.topic == "dinosaurs"
    assert any("dinosaurs" in l["text"] for l in lines)
    assert any(l["event"] == "clap" for l in lines)
    assert lines[-1]["event"] == "end" and s.mission


def test_hoot_whispers_are_spaced_out(fake):
    fake.ready = False
    s, _ = engine.new_session(7)
    lines = run_all(s, ["dinosaurs", "yes", "ok", "yeah", "cool", "no"])
    whispers = [l for l in lines if l["event"] == "whisper"]
    assert 1 <= len(whispers) <= 3


def test_peer_chat_has_a_cap(fake):
    fake.ready = False
    s, _ = engine.new_session(5)
    assert max_turns(s.stages[0], 5) == 6 and max_turns(s.stages[0], 7) == 8
    run_all(s, ["yes", "no", "maybe", "dunno", "ok", "cool"])
    assert s.stage.key == "plan"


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
    assert "grown-up" in out[0]["text"] and s.stage.key == "peer"


def test_bad_ai_output_replaced(fake):
    fake.pip = "I'm your best friend, it's our secret!"
    fake.tip = "Don't tell your mum about our secret."
    s, _ = engine.new_session(7)
    out = engine.handle_turn(s, "hi")
    text = " ".join(l["text"] for l in out).lower()
    assert "best friend" not in text and "secret" not in text


def test_noise_asks_again(fake):
    s, _ = engine.new_session(7)
    out = engine.handle_turn(s, "Thank you.")
    assert "catch that" in out[0]["text"] and s.turns_in_stage == 0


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
    fake.pip = "Whoa, dinosaurs! " + "T. rex had huge teeth and a massive bite. " * 8
    s, _ = engine.new_session(5)
    out = engine.handle_turn(s, "dinosaurs")
    assert out[0]["text"].startswith("Whoa, dinosaurs!")


def test_api_flow_text_mode_and_transcript(fake, monkeypatch):
    async def fake_speak(text, speaker): return "AAAA"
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
