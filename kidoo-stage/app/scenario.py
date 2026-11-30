"""'Forest Stage' show-and-tell scenario — a fixed state machine.

The code decides which step we are on. The AI only writes one short line for the
current step; it cannot jump around or start free chat.
"""
from dataclasses import dataclass, field
from typing import Optional

COACH = "coach"    # Hoot the owl — warm adult voice, gives guidance + feedback
FRIEND = "friend"  # Pip the bunny — child voice, sits in the audience


@dataclass
class Stage:
    key: str
    goal: str                      # what the child should do (for prompts)
    opener: str                    # pre-written line said when the step starts
    opener_speaker: str = COACH
    ages: tuple = (5, 7)           # which ages use this step
    llm_opener: bool = False       # opener written by the AI (needs the topic)


STAGES = [
    Stage("topic",
          "say what they want to talk about (a toy, a pet, or a favourite food)",
          "Hello, superstar! I'm Hoot the owl. Today you can talk to our forest friends. "
          "What do you want to tell them about? A toy, a pet, or your favourite food?"),
    Stage("what",
          "say one sentence that tells what it is, like 'This is my teddy'",
          "Great choice! First, tell me what it is. You can start with: This is my..."),
    Stage("look",
          "say what it looks like (colour, size, shape)",
          "Lovely! Now, what does it look like? What colour is it? Is it big or small?",
          ages=(7,)),
    Stage("why",
          "say why they like it",
          "Wonderful! Last part: why do you like it? You can say: I like it because..."),
    Stage("stage",
          "give the whole short talk to the audience, starting with 'Hello everyone'",
          "You're ready! The forest friends are sitting on their logs. Stand up tall, take a big "
          "breath, and tell them everything. Start with: Hello everyone!"),
    Stage("question",
          "answer one easy question from Pip the bunny in the audience",
          "", opener_speaker=FRIEND, llm_opener=True),
    Stage("feedback", "listen to the coach", "", llm_opener=True),
]


def stages_for(age: int):
    band = 5 if age <= 5 else 7
    return [s for s in STAGES if band in s.ages]


# Pre-written safe lines (used when the AI output fails the filter, or the child goes off task).
RETRY_LINE = "I couldn't quite hear you. Hold the button and say it again, nice and loud!"
FALLBACK = {
    "topic": "That sounds fun! Can you tell me: a toy, a pet, or a favourite food?",
    "what": "Good try! Say: This is my... and then its name.",
    "look": "Good thinking! Tell me one colour it has.",
    "why": "You can say: I like it because... and then one reason.",
    "stage": "Big brave voice! Say: Hello everyone, and tell them about it.",
    "question": "Good answer!",
    "feedback": "You did a brilliant job today. Tonight, tell your family about it at dinner!",
}
REDIRECT_LINE = "That's a great question! Let's ask a grown-up about that later. Now, back to our talk."
UNSAFE_LINE = "Hmm, let's use kind words in the forest. Back to our talk!"
DISTRESS_LINE = ("Thank you for telling me. That sounds really important. "
                 "Let's stop here and go find a grown-up you trust to talk to, okay?")
TIME_UP_LINE = "We're out of time for today. You were so brave! See you next time."

PERSONA = """You are Hoot, a kind owl coach helping a {age}-year-old child practise a tiny "show and tell" talk in English.
Rules you must always follow:
- Speak simply for a {age}-year-old. Short sentences. Max {max_words} words in total.
- Be warm and encouraging. Never say the child was wrong. Never correct grammar directly; instead model the right words ("You can say: ...").
- Only help with the current step. Do not teach facts, answer questions about the world, or talk about yourself.
- Never ask for the child's real name, school, address, phone, or family details.
- Never call yourself the child's friend or best friend. Never mention secrets.
- English only, even if the child mixes languages — that is fine, just carry on kindly.
"""


@dataclass
class Session:
    id: str
    age: int
    started: float
    stage_index: int = 0
    turns_in_stage: int = 0
    topic: Optional[str] = None
    transcript: list = field(default_factory=list)   # [(speaker, text)] — kept in memory only
    ended: bool = False
    end_reason: Optional[str] = None
    mission: Optional[str] = None

    @property
    def stages(self):
        return stages_for(self.age)

    @property
    def stage(self) -> Stage:
        return self.stages[self.stage_index]


def step_prompt(s: Session, child_text: str) -> str:
    """Instruction for the AI's reply on the current step. Returns JSON."""
    st = s.stage
    topic = s.topic or "not chosen yet"
    if st.key == "topic":
        task = ("The child should name a topic. If they named something they can talk about, "
                "praise it in one short sentence and set advance=true and topic to a 1-3 word name "
                "(e.g. 'my teddy'). If not, gently offer the three choices again with advance=false.")
    elif st.key == "stage":
        task = ("The child just gave their talk to the audience. Say one short happy line like the "
                "audience loved it (do not give tips yet). Always set advance=true.")
    elif st.key == "question":
        task = ("The child answered Pip's question. Reply as Hoot with one short warm line. Always advance=true.")
    else:
        task = (f"The child should {st.goal}. If they made any real attempt, praise one specific thing "
                f"they said and set advance=true. If not, give one tiny hint with a sentence starter "
                f"(\"You can say: ...\") and advance=false.")
    return (f"Topic: {topic}\nCurrent step: {st.goal}\nChild said: \"{child_text}\"\n\n{task}\n\n"
            'Reply ONLY with JSON: {"say": "...", "advance": true or false, "topic": "... or null"}')


def friend_question_prompt(s: Session) -> str:
    style = "a yes/no question" if s.age <= 5 else "one very easy question"
    return (f"You are Pip, a little bunny in the audience. The child (age {s.age}) just talked about "
            f"{s.topic or 'something they love'}. Their talk: \"{last_child_line(s)}\".\n"
            f"Say 'Wow!' and ask {style} about it. Max 15 words. Never ask about real names, school, or where they live.\n"
            'Reply ONLY with JSON: {"say": "..."}')


def feedback_prompt(s: Session) -> str:
    child_lines = " | ".join(t for sp, t in s.transcript if sp == "child")
    return (f"The practice is finished. Everything the child said: \"{child_lines}\".\n"
            f"As Hoot, give feedback for a {s.age}-year-old:\n"
            "1) one specific praise about something they actually said,\n"
            "2) one tiny tip (e.g. a louder voice, look at the friends, start with 'Hello everyone'),\n"
            f"3) a real-life mission: tell their family about {s.topic or 'it'} at dinner tonight.\n"
            "Max 38 words total.\n"
            'Reply ONLY with JSON: {"say": "...", "mission": "short mission for the parent screen"}')


def last_child_line(s: Session) -> str:
    for sp, t in reversed(s.transcript):
        if sp == "child":
            return t
    return ""
