"""'Forest Stage' — a structured but natural conversation that ends in a short talk.

The code decides which step we are on (the cage). Inside each step the AI talks
naturally, like a fun older cousin — the children are native English speakers.
"""
from dataclasses import dataclass, field
from typing import Optional

COACH = "coach"    # Hoot the owl — warm adult voice
FRIEND = "friend"  # Pip the bunny — child voice, sits in the audience


@dataclass
class Stage:
    key: str
    goal: str                 # what this step is for (goes into the prompt)
    opener: str               # line said when the step starts ({topic} is filled in)
    opener_speaker: str = COACH
    min_turns: int = 1        # child turns before the AI may move on
    max_turns: int = 3        # hard cap — then the code moves on anyway
    llm_opener: bool = False  # opener written by the AI


STAGES = [
    Stage("chat",
          "warm-up chat: find out what the kid is really into and get them talking about it freely",
          "Hey! I'm Hoot. Before we do anything else, tell me something you're really into "
          "at the moment. Dinosaurs, a game, a show, a sport, anything at all.",
          min_turns=2, max_turns=4),
    Stage("plan",
          "help them shape what they just told you into a mini talk: a way to start, "
          "two or three things to say, and a way to finish. Keep it fun and quick, not a lesson",
          "Okay, you clearly know heaps about {topic}. The forest crew would love to hear about it. "
          "How do you reckon you'd kick off your talk?",
          min_turns=1, max_turns=3),
    Stage("stage",
          "give the talk to the audience",
          "Right, the whole crew's sitting on the logs and they're keen to hear about {topic}. "
          "Take a big breath, and whenever you're ready, go for it!",
          max_turns=1),
    Stage("question",
          "answer a question from Pip, a kid in the audience",
          "", opener_speaker=FRIEND, llm_opener=True, max_turns=1),
    Stage("feedback", "feedback", "", llm_opener=True),
]


def stages_for(age: int):
    return STAGES


def max_turns(stage: Stage, age: int) -> int:
    # Younger kids get a slightly shorter chat and planning step.
    if age <= 5 and stage.key in ("chat", "plan"):
        return max(stage.min_turns, stage.max_turns - 1)
    return stage.max_turns


# Pre-written safe lines (used when the AI output fails the filter, or the child goes off task).
RETRY_LINE = "Sorry, I didn't catch that. Hold the button down the whole time you're talking and try again."
FALLBACK = {
    "chat": "Ooh, tell me more about that. What's the best bit?",
    "plan": "Nice. What's one cool thing you'd want everyone to know?",
    "stage": "That was awesome. Everyone was listening the whole time!",
    "question": "Great answer!",
    "feedback": "You did a really good job up there. Tomorrow, try telling someone at school about it!",
}
REDIRECT_LINE = "Good question! That one's better for a grown-up, so ask them later. Anyway, back to it."
UNSAFE_LINE = "Let's keep it friendly in the forest. Anyway, back to it."
DISTRESS_LINE = ("Thanks for telling me that. It sounds really important. "
                 "Let's stop here so you can go and talk to a grown-up you trust, okay?")
TIME_UP_LINE = "That's all the time we've got today. You were brave up there. See you next time!"

PERSONA = """You are Hoot, a warm, funny, curious owl who helps kids feel comfortable talking and sharing with other people.
You're talking with a {age}-year-old kid in Australia. English is their everyday language. They are NOT learning English.

How you talk:
- Like a fun, switched-on older cousin or a great primary-school teacher: natural everyday Australian English, normal pace, real vocabulary. A {age}-year-old easily knows words like "enormous", "carnivore", "awesome", "reckon", "we're running out of time".
- Never talk down, never over-simplify, no baby talk, no teacher-voice.
- Be genuinely interested. Follow their lead and react to what they actually said, with specifics. If they love dinosaurs, get excited about dinosaurs with them.
- Usually 1-3 sentences, then one real question back. Max {max_words} words.
- Praise rarely and specifically. Never say "superstar", "great job" or "well done" every turn.
- Only give example sentences ("you could say...") if they seem stuck.
- One-word answers and mumbling are normal. Keep it relaxed and keep the conversation going.

Rules you always follow:
- Stay on the current step. Short fun facts about THEIR topic are fine; anything off-topic goes to "ask a grown-up".
- Never ask for their real name, school, address, phone number, or family details.
- Never call yourself their best friend, never talk about secrets, never say you love them.
- If they ask whether you're real, be honest: you're a computer helper, not a real owl.
- Keep anything scary at kid level (a T. rex eating other dinosaurs is fine; gore is not).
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


def recent_dialogue(s: Session, n: int = 14) -> str:
    who = {"child": "Kid", COACH: "Hoot", FRIEND: "Pip"}
    return "\n".join(f"{who.get(sp, sp)}: {t}" for sp, t in s.transcript[-n:])


def step_prompt(s: Session) -> str:
    """Instruction for Hoot's next line. Returns JSON."""
    st = s.stage
    can_move_on = s.turns_in_stage >= st.min_turns
    if st.key == "chat":
        task = ("Reply naturally and ask one follow-up question about what they said. "
                + ("If they've told you enough about something they're into to give a tiny talk about it, "
                   "set advance=true and topic to a short name for it (e.g. 'dinosaurs', 'Minecraft'). "
                   if can_move_on else "Set advance=false (keep chatting a bit first). ")
                + "Otherwise advance=false.")
    elif st.key == "plan":
        task = ("Help them shape a mini talk: how to start, a couple of things to say, how to finish. "
                "React to their idea, maybe suggest one small improvement in a fun way. "
                "When they have a start and at least one or two things to say, set advance=true "
                "and finish with something encouraging (don't introduce the stage yourself).")
    elif st.key == "stage":
        task = ("They just gave their talk to the audience. React like the audience loved it, mention one "
                "specific thing they said. No tips yet. Max 25 words. advance=true.")
    else:  # question
        task = "They just answered Pip's question. React warmly in one short sentence. advance=true."
    return (f"Current step: {st.goal}\nTopic: {s.topic or 'not chosen yet'}\n\n"
            f"Recent conversation:\n{recent_dialogue(s)}\n\n{task}\n\n"
            'Reply ONLY with JSON: {"say": "...", "advance": true or false, "topic": "... or null"}')


def friend_question_prompt(s: Session) -> str:
    return (f"You are Pip, a curious {s.age}-year-old bunny in the audience. Another kid just gave a short talk "
            f"about {s.topic or 'something they love'}. Their talk: \"{last_child_line(s)}\".\n"
            "Say something short and genuine (like 'Whoa, that's so cool!') and ask ONE question a real kid "
            "would ask about it. Sound like a real Aussie kid, not an adult. Max 20 words. "
            "Never ask about names, school, or where they live.\n"
            'Reply ONLY with JSON: {"say": "..."}')


def feedback_prompt(s: Session) -> str:
    child_lines = " | ".join(t for sp, t in s.transcript if sp == "child")
    return (f"The practice is finished. Everything the kid said today: \"{child_lines}\".\n"
            f"As Hoot, wrap up for a {s.age}-year-old, naturally, like a cool older cousin:\n"
            "1) one specific thing they did well (quote or mention something they actually said),\n"
            "2) one small thing to try next time (e.g. a bigger voice, looking at the audience, a strong first line),\n"
            f"3) a real-life mission: tell someone at school (or a friend) about {s.topic or 'it'} this week.\n"
            "Warm but not gushing. Max 55 words.\n"
            'Reply ONLY with JSON: {"say": "...", "mission": "the mission in one short sentence, for the parent screen"}')


def last_child_line(s: Session) -> str:
    for sp, t in reversed(s.transcript):
        if sp == "child":
            return t
    return ""
