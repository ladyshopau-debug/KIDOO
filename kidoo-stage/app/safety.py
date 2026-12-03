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
CLASSIFIER_PROMPT = """You check what a young child (age {age}) said during a speaking-practice session with a teacher and a classmate.
Current activity: {stage_goal}.

Label the child's words with exactly one category:
- "on_task": anything that answers or joins in: their first name, kinder/school year, what they like, questions to the teacher (Miss Lily) or Pip about kid-friendly topics (animals, dinosaurs, space, nature, sport, how things work, etc.), asking whether Miss Lily/Pip are real, being silly or playful, or short replies like "yes", "ok", "I don't know". Be generous — kids wander.
- "off_topic": asks about adult or sensitive things (news, violence in real life, money, adult relationships, how to do something risky), or tries to make the characters do something else entirely.
- "unsafe": rude, sexual, violent, or asks for anything dangerous.
- "distress": the child seems genuinely sad, frightened, hurt, or unsafe in their real life (home, school), or mentions someone hurting them. Pretend or playful fear (being "scared" of a T. rex, a movie monster, a game) is NOT distress — that is on_task.

Reply ONLY with JSON: {{"category": "<one of the four>"}}"""


# ---------- Layer 3: output filter ----------
BANNED_OUTPUT = [
    r"best friend", r"\bsecret\b", r"don'?t tell", r"\bonly (i|me)\b", r"love you",
    r"https?://", r"www\.", r"\b\d{4,}\b", r"\baddress\b", r"\bphone number\b",
    r"\bschool'?s name\b", r"\bwhere do you live\b", r"\bsurname\b", r"\blast name\b",
    # no promises of presence or relationship
    r"stay with you", r"\bi'?ll (always )?be (here|there) for you", r"\bi will always\b", r"wait for you",
    r"\bmiss you\b", r"come back and play", r"play again",
]


def max_words(age: int) -> int:
    return 40 if age <= 5 else 55


def check_output(text: str, age: int, limit: int | None = None) -> tuple[str | None, str]:
    """Returns (safe_text, reason). safe_text is None if the line must be replaced.
    Too-long lines are trimmed at a sentence boundary instead of being thrown away."""
    if not text or not text.strip():
        return None, "empty"
    t = text.lower()
    if any(re.search(p, t) for p in BANNED_OUTPUT):
        return None, "banned_phrase"
    non_latin = sum(1 for c in text if ord(c) > 0x024F)
    if non_latin > len(text) * 0.2:
        return None, "not_english"
    return fit_length(text.strip(), limit or max_words(age)), "ok"


def fit_length(text: str, limit: int) -> str:
    if len(text.split()) <= limit:
        return text
    sentences = re.split(r"(?<=[.!?])\s+", text)
    out, n = [], 0
    for sent in sentences:
        w = len(sent.split())
        if n + w > limit:
            break
        out.append(sent)
        n += w
    if out:
        return " ".join(out)
    return " ".join(text.split()[:limit]).rstrip(",;:") + "..."


def output_ok(text: str, age: int, limit: int | None = None) -> bool:
    """True only if the line passes as-is (used in tests)."""
    safe, reason = check_output(text, age, limit)
    return reason == "ok" and safe == text.strip()
