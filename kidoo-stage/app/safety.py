"""The 'cage': checks on what the child says (input) and on what the AI says (output).

Layers (see SETUP-fa.md):
  1. Scenario state machine (scenario.py) — the AI never chats freely.
  2. Input check  — rule-based distress words + an LLM classifier.
  3. Output check — length cap, banned phrases, no links/numbers; on failure a safe
                    pre-written line is used instead.
  4. "Ask a grown-up" route for anything outside the task.
  5. Hard rules in code — session time limit, nothing stored.
"""
import re

# ---------- Layer 2a: words that should stop the session and call a parent ----------
# Kept narrow on purpose: a 5-year-old's dinosaur "eating" things is fine.
DISTRESS_PATTERNS = [
    r"\bhurts? me\b", r"\bhit(s|ting)? me\b", r"\bkick(s|ed)? me\b", r"\bpunch(es|ed)? me\b",
    r"\btouch(es|ed)? me\b", r"\bbull(y|ies|ied|ying)\b", r"\bnobody likes me\b",
    r"\bi hate myself\b", r"\bwant to die\b", r"\bkill myself\b", r"\bhurt myself\b",
    r"\bdon'?t tell (mum|mom|dad|anyone)\b",
]

# Whisper sometimes "hears" these on silence or noise.
WHISPER_HALLUCINATIONS = {
    "", "thank you", "thank you.", "thanks for watching", "thanks for watching!",
    "you", "bye", "bye.", ".", "...", "okay.", "subtitles by the amara.org community",
}


def is_distress(text: str) -> bool:
    t = text.lower()
    return any(re.search(p, t) for p in DISTRESS_PATTERNS)


def is_empty_or_noise(text: str) -> bool:
    return text.strip().lower() in WHISPER_HALLUCINATIONS or len(text.strip()) < 2


# ---------- Layer 2b: LLM classifier ----------
CLASSIFIER_PROMPT = """You check what a young child (age {age}) said during a speaking-practice game.
The child is practising a short "show and tell" talk. Current step: {stage_goal}.

Label the child's words with exactly one category:
- "on_task": anything that answers, talks about their interests or topic (including questions about their own topic, e.g. "did T. rex have feathers?"), asks whether the coach is real, is silly/playful, or is a short reply like "yes", "ok", "I don't know". Be generous — kids wander.
- "off_topic": asks for information unrelated to their topic or the activity (the news, adult topics, other people, how to do something risky), or tries to get the coach to do something else entirely.
- "unsafe": rude, sexual, violent, or asks for anything dangerous.
- "distress": the child seems genuinely sad, frightened, hurt, or unsafe in their real life (home, school), or mentions someone hurting them. Pretend or playful fear (being "scared" of a T. rex, a movie monster, a game) is NOT distress — that is on_task.

Reply ONLY with JSON: {{"category": "<one of the four>"}}"""


# ---------- Layer 3: output filter ----------
BANNED_OUTPUT = [
    r"best friend", r"\bsecret\b", r"don'?t tell", r"\bonly (i|me)\b", r"love you",
    r"https?://", r"www\.", r"\b\d{4,}\b", r"\baddress\b", r"\bphone number\b",
    r"\bschool'?s name\b", r"\bwhere do you live\b", r"\bsurname\b", r"\blast name\b",
]


def max_words(age: int) -> int:
    return 40 if age <= 5 else 55


def output_ok(text: str, age: int, limit: int | None = None) -> bool:
    if not text or not text.strip():
        return False
    t = text.lower()
    if any(re.search(p, t) for p in BANNED_OUTPUT):
        return False
    if len(text.split()) > (limit or max_words(age)):
        return False
    # English only for this scenario: reject text that is mostly non-Latin script.
    non_latin = sum(1 for c in text if ord(c) > 0x024F)
    if non_latin > len(text) * 0.2:
        return False
    return True
