"""'Forest School' — chat with Pip (a kid), then a mini talk to the forest crew.

Characters:
  Pip  — a bunny the same age as the child, a new classmate at forest school (child voice).
         The child practises a real two-way conversation with Pip.
  Hoot — the owl teacher (adult voice). Mostly quiet; whispers short coaching tips,
         then helps with the talk and gives feedback.

The code decides which step we are on (the cage). Inside each step the AI talks naturally.
"""
from dataclasses import dataclass, field
from typing import Optional

COACH = "coach"    # Hoot
FRIEND = "friend"  # Pip


@dataclass
class Stage:
    key: str
    goal: str
    opener: list                  # [(speaker, text)] said when the step starts; {topic} filled in
    min_turns: int = 1
    max_turns: int = 3


STAGES = [
    Stage("peer",
          "a real back-and-forth chat between the kid and Pip, like two kids meeting at school",
          [(COACH, "Hey! I'm Hoot, the teacher here at forest school. This is Pip. Pip's new and doesn't know anyone yet."),
           (FRIEND, "Hi! I'm Pip. What sort of stuff do you like doing?")],
          min_turns=5, max_turns=8),
    Stage("plan",
          "help them shape a mini talk about their favourite thing: a way to start, two or three things to say, a way to finish",
          [(FRIEND, "You know heaps about {topic}! You should tell everyone at log circle!"),
           (COACH, "Pip's right, that'd be a great talk. How do you reckon you'd kick it off?")],
          min_turns=1, max_turns=3),
    Stage("stage",
          "give the talk to the forest crew",
          [(COACH, "Okay, the whole crew's on the logs and they're keen to hear about {topic}. "
                   "Big breath, and whenever you're ready, go for it!")],
          max_turns=1),
    Stage("question", "answer Pip's question from the audience", [], max_turns=1),
    Stage("feedback", "feedback", []),
]


def stages_for(age: int):
    return STAGES


def max_turns(stage: Stage, age: int) -> int:
    if age <= 5 and stage.key in ("peer", "plan"):
        return max(stage.min_turns, stage.max_turns - 2 if stage.key == "peer" else stage.max_turns - 1)
    return stage.max_turns


def min_turns(stage: Stage, age: int) -> int:
    if age <= 5 and stage.key == "peer":
        return 4
    return stage.min_turns


TIP_GAP = 2   # Hoot whispers at most once every this many kid turns

RETRY_LINE = "Sorry, I didn't catch that. Hold the button down the whole time you're talking and try again."
FALLBACK = {
    "peer": "Cool! What else do you like?",
    "plan": "Nice. What's one awesome thing you'd want everyone to know?",
    "stage": "That was awesome. Everyone was listening the whole time!",
    "question": "Great answer!",
    "feedback": "You did a really good job today. This week, try telling someone at school about it!",
}
REDIRECT_LINE = "Good question! That one's better for a grown-up, so ask them later. Anyway, back to it."
UNSAFE_LINE = "Let's keep it friendly at forest school. Anyway, back to it."
DISTRESS_LINE = ("Thanks for telling me that. It sounds really important. "
                 "Let's stop here so you can go and talk to a grown-up you trust, okay?")
TIME_UP_LINE = "That's all the time we've got today. You were great to chat with. See you next time!"

SHARED_RULES = """Rules you always follow:
- The kid is {age}, lives in Australia, and speaks English as their everyday language (NOT a learner). Never talk down, no baby talk.
- Never ask for their real name, school, address, phone number, or family details.
- Never say you're their best friend, never talk about secrets, never say you love them.
- If asked whether you're real: be honest, you're a computer character, not a real animal.
- Keep anything scary at kid level. Short fun facts about THEIR interests are fine; other topics go to "ask a grown-up".
"""

PIP_PERSONA = """You are Pip, a bunny who is a {age}-year-old kid, new at forest school. You're chatting with another kid you just met.
Talk exactly like a real Aussie {age}-year-old: short, enthusiastic, natural, a bit silly sometimes ("No way!", "That's so cool!", "Same!").
Take turns like a real conversation:
- React to what they actually said.
- Sometimes share something about yourself. You love carrots, jumping contests, digging tunnels, soccer, drawing and dinosaurs. Stay consistent with what you've already said.
- Ask them a question only some of the time. Leave gaps so THEY practise asking YOU things.
- If they ask you something, answer it properly and with enthusiasm.
1-2 short sentences, max 25 words.
""" + SHARED_RULES

HOOT_PERSONA = """You are Hoot, a warm, funny owl teacher at forest school who helps kids feel comfortable talking with other kids and in front of a group.
Talk like a fun, switched-on primary-school teacher: natural everyday Australian English, real vocabulary, normal pace.
Be genuinely interested and specific. Praise rarely and specifically, never "superstar" or "great job" every time.
Usually 1-3 sentences. Max {max_words} words.
""" + SHARED_RULES


@dataclass
class Session:
    id: str
    age: int
    started: float
    stage_index: int = 0
    turns_in_stage: int = 0
    topic: Optional[str] = None
    transcript: list = field(default_factory=list)   # [(speaker, text)] — memory only
    ended: bool = False
    end_reason: Optional[str] = None
    mission: Optional[str] = None
    last_tip_turn: int = -99
    total_turns: int = 0

    @property
    def stages(self):
        return stages_for(self.age)

    @property
    def stage(self) -> Stage:
        return self.stages[self.stage_index]


def recent_dialogue(s: Session, n: int = 14) -> str:
    who = {"child": "Kid", COACH: "Hoot", FRIEND: "Pip"}
    return "\n".join(f"{who.get(sp, sp)}: {t}" for sp, t in s.transcript[-n:])


def peer_prompt(s: Session) -> str:
    st = s.stage
    can_move_on = s.turns_in_stage >= min_turns(st, s.age)
    tip_allowed = s.total_turns - s.last_tip_turn >= TIP_GAP
    return (f"Conversation so far:\n{recent_dialogue(s)}\n\n"
            "Write Pip's next line.\n"
            + ("Also decide if Hoot the teacher should whisper ONE short coaching tip to the kid (max 18 words, "
               "start with 'Psst,' or similar). Only when it really helps, for example: the kid gave two very short "
               "answers in a row (suggest adding a bit more), the kid hasn't asked Pip anything for a while "
               "(suggest asking Pip a question back), or the kid just did something great socially, like asking Pip "
               "a question or sharing an idea (name exactly what they did well). Otherwise null.\n"
               if tip_allowed else "Hoot stays quiet this turn: hoot_tip must be null.\n")
            + ("If the kid has clearly told Pip about something they're really into, set ready=true and topic to "
               "a short name for it (e.g. 'dinosaurs', 'soccer'). " if can_move_on else "Set ready=false. ")
            + "\nReply ONLY with JSON: "
              '{"pip_say": "...", "hoot_tip": "... or null", "ready": true or false, "topic": "... or null"}')


def hoot_step_prompt(s: Session) -> str:
    st = s.stage
    if st.key == "plan":
        task = ("Help them shape a mini talk: how to start, a couple of things to say, how to finish. "
                "React to their idea, maybe suggest one small improvement in a fun way. "
                "When they have a start and at least one or two things to say, set advance=true "
                "and end with something encouraging (don't introduce the stage yourself).")
    elif st.key == "stage":
        task = ("They just gave their talk to the forest crew. React like the crew loved it, mention one "
                "specific thing they said. No tips yet. Max 25 words. advance=true.")
    else:
        task = "They just answered Pip's question. React warmly in one short sentence. advance=true."
    return (f"Current step: {st.goal}\nTopic: {s.topic or 'not chosen yet'}\n\n"
            f"Conversation so far:\n{recent_dialogue(s)}\n\n{task}\n\n"
            'Reply ONLY with JSON: {"say": "...", "advance": true or false}')


def friend_question_prompt(s: Session) -> str:
    return (f"Conversation so far:\n{recent_dialogue(s, 6)}\n\n"
            f"The kid just gave a short talk about {s.topic or 'their favourite thing'} to the whole forest crew. "
            "You're sitting in the audience. Say something short and genuine (like 'Whoa, that was so cool!') "
            "and ask ONE question a real kid would ask about it. Max 20 words.\n"
            'Reply ONLY with JSON: {"say": "..."}')


def feedback_prompt(s: Session) -> str:
    return (f"Conversation today:\n{recent_dialogue(s, 40)}\n\n"
            f"As Hoot, wrap up for a {s.age}-year-old, warmly but not gushing:\n"
            "1) one specific thing they did well chatting with Pip (e.g. asked a question, shared something, kept it going),\n"
            "2) one specific thing they did well in their talk,\n"
            "3) one small thing to try next time,\n"
            f"4) a real-life mission: this week, start a chat with someone at school about {s.topic or 'something you love'}, "
            "and ask them a question back.\n"
            "Max 60 words.\n"
            'Reply ONLY with JSON: {"say": "...", "mission": "the mission in one short sentence, for the parent screen"}')


def last_child_line(s: Session) -> str:
    for sp, t in reversed(s.transcript):
        if sp == "child":
            return t
    return ""
