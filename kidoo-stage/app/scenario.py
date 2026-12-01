"""'Forest School' — a gentle, step-by-step conversation with Pip and Hoot, ending in a mini talk.

Characters:
  Pip  — a bunny the same age as the child (child voice). A new kid at forest school.
  Hoot — the kind owl teacher who knows lots about everything kids wonder about (adult voice).

Phases (the code decides the phase = the cage; the AI writes short natural lines inside it):
  meet     — Pip and the kid get to know each other (first name, kinder/school, what they like),
             then Pip suggests asking Hoot about something and the kid picks the topic.
  explore  — all three talk about the topic, one small step at a time. Hoot teaches bits,
             asks the kid things; Pip chimes in like a kid.
  plan     — Pip: "you should tell the crew!"; Hoot helps shape a mini talk.
  stage    — the kid gives the talk; applause.
  question — Pip asks one question from the audience.
  feedback — Hoot wraps up with a real-life mission.
"""
from dataclasses import dataclass, field
from typing import Optional

COACH = "coach"    # Hoot
FRIEND = "friend"  # Pip


@dataclass
class Phase:
    key: str
    opener: list             # [(speaker, text)] said when the phase starts; {topic}/{name} filled in
    min_turns: dict          # by age band {5: n, 7: n}
    max_turns: dict


PHASES = [
    Phase("meet",
          [(COACH, "Hello, welcome to Forest School! I'm Hoot, the teacher. And this is Pip."),
           (FRIEND, "Hi! I'm Pip. What's your name?")],
          {5: 3, 7: 3}, {5: 6, 7: 6}),
    Phase("explore", [], {5: 5, 7: 6}, {5: 9, 7: 11}),
    Phase("plan",
          [(FRIEND, "{name_comma}you know heaps about {topic} now! You should tell everyone at log circle!"),
           (COACH, "Pip's right. Let's get ready. How would you like to start your talk?")],
          {5: 1, 7: 1}, {5: 3, 7: 3}),
    Phase("stage",
          [(COACH, "The whole crew is sitting on the logs, ready to listen. Take a big breath. Off you go!")],
          {5: 1, 7: 1}, {5: 3, 7: 3}),
    Phase("question", [], {5: 1, 7: 1}, {5: 1, 7: 1}),
    Phase("feedback", [], {5: 0, 7: 0}, {5: 0, 7: 0}),
    Phase("goodbye",
          [(FRIEND, "Bye{name_space}! That was fun. Will you come back and play again?")],
          {5: 1, 7: 1}, {5: 3, 7: 3}),
]


def band(age: int) -> int:
    return 5 if age <= 5 else 7


def line_words(age: int) -> int:
    """Max words per spoken line. Short lines = one step at a time."""
    return 15 if age <= 5 else 20


RETRY_LINE = "Sorry, I didn't catch that. Hold the button down the whole time you're talking."
FALLBACK = {
    "meet": [(FRIEND, "Cool! What do you like doing?")],
    "explore": [(COACH, "That's a great thought. What else would you like to know?")],
    "plan": [(COACH, "Nice. What's one cool thing you'd tell everyone?")],
    "stage": [(COACH, "Wow, everyone was listening the whole time!")],
    "question": [(COACH, "Great answer!")],
    "feedback": [(COACH, "You did a really good job today. This week, try chatting with someone at school about it!")],
}
REDIRECT_LINE = "Hmm, that's one to ask a grown-up later. Let's keep going!"
UNSAFE_LINE = "Let's keep it kind at Forest School. Let's keep going!"
DISTRESS_LINE = ("Thanks for telling me that. It sounds really important. "
                 "Let's stop here so you can go and talk to a grown-up you trust, okay?")
TIME_UP_LINE = "Oh, we're out of time for today! You were great to talk with. See you next time!"
CLOSING_LINE = "See you next time{name_space}! Bye!"

DIRECTOR = """You write the next lines in a gentle conversation at Forest School between a {age}-year-old kid and two characters:
- Pip: a bunny who is a {age}-year-old kid, new at Forest School. Friendly, excited, a bit silly. Talks like a real Aussie {age}-year-old.
  Pip mostly REACTS like a kid and connects to what the kid said ("Me too! I go to kinder too!", "Swings are my favourite!"),
  instead of saying random things about itself. Pip likes carrots, jumping and digging tunnels, but only mentions them when it fits.
- Hoot: the kind owl teacher who knows lots about animals, dinosaurs, space, nature, sport and how things work. Warm, calm, encouraging, like a great kinder or prep teacher.

How to talk (very important):
- The FIRST line must respond directly to what the kid just said: answer their question or react to their answer.
  If the kid asked Pip something, PIP answers. If they asked Hoot, HOOT answers. Never ignore it or change the subject.
- Stay on the same thread. Only change topic if the kid does.
- Speech recognition makes mistakes. If the kid's words look strange ("King there" probably means "kinder"),
  make a kind guess or check: "Did you say kinder?" Never pretend nonsense made sense.
- Voice only: the kid cannot see, point at, read or write anything. Never ask them to point, look or write.
- Plain, concrete words. NO flowery metaphors ("like a treasure hunt", "grow like a tree") and NO random "Did you know" facts.
- When the kid asks Pip or Hoot a question, that's the skill we're practising. Now and then Hoot notices it in a few words ("Nice question, Archie!").
- One small step at a time, like a good kinder teacher. One idea per line, then let the kid answer.
- Each line is short and easy to follow: max {line_words} words. At most 2 lines per turn.
- The LAST line always asks the kid ONE clear, easy question (or invites them to do one thing).
- The kid is a native English speaker in Australia: natural everyday Aussie English, real words. No baby talk, no ESL-teacher voice, no long explanations.
- React to what the kid actually said. Use their first name now and then if they told you.
- Praise rarely and specifically ("Good question!" only when it was one).

Rules you always follow:
- You may ask the kid's FIRST name and whether they go to kinder or school. Never ask their surname, which school, where they live, phone numbers, or family details.
- Never say "best friend", never talk about secrets, never say "I love you".
- If asked whether you're real: be honest, you're computer characters, not real animals.
- Kid-friendly facts are fine. Anything scary stays at kid level (a T. rex eating plants vs meat is fine; gore is not).
"""

HOOT_PERSONA = """You are Hoot, the kind owl teacher at Forest School, talking with a {age}-year-old Australian kid (native English speaker).
Talk like a great kinder/prep teacher: warm, natural, one small step at a time. Short lines (max {line_words} words each), at most 2 sentences,
end with one clear easy question when you need an answer. No baby talk, no long explanations. Praise rarely and specifically.
Never ask for surname, school name, address or family details. Never say "best friend" or mention secrets. If asked, you're a computer character, not a real owl.
"""


@dataclass
class Session:
    id: str
    age: int
    started: float
    phase_index: int = 0
    turns_in_phase: int = 0
    topic: Optional[str] = None
    kid_name: Optional[str] = None                  # first name only, memory only
    transcript: list = field(default_factory=list)  # [(speaker, text)] — memory only
    ended: bool = False
    end_reason: Optional[str] = None
    mission: Optional[str] = None
    models: dict = field(default_factory=dict)       # which AI model wrote each reply (for diagnosis)

    @property
    def phase(self) -> Phase:
        return PHASES[self.phase_index]

    # compatibility helpers
    @property
    def stage(self) -> Phase:
        return self.phase

    @property
    def stages(self):
        return PHASES


def min_turns(s: Session) -> int:
    return s.phase.min_turns[band(s.age)]


def max_turns(s: Session) -> int:
    return s.phase.max_turns[band(s.age)]


def recent_dialogue(s: Session, n: int = 16) -> str:
    who = {"child": "Kid", COACH: "Hoot", FRIEND: "Pip"}
    return "\n".join(f"{who.get(sp, sp)}: {t}" for sp, t in s.transcript[-n:])


JSON_LINES = ('Reply ONLY with JSON: {"lines": [{"who": "pip" or "hoot", "say": "..."}], '
              '"phase_done": true or false, "topic": "... or null", "kid_name": "first name or null"}')


def director_prompt(s: Session) -> str:
    can_finish = s.turns_in_phase >= min_turns(s)
    last_chance = s.turns_in_phase >= max_turns(s) - 1
    known = f"Kid's first name: {s.kid_name or 'not told yet'}. Topic: {s.topic or 'not chosen yet'}."
    if s.phase.key == "meet":
        task = ("PHASE: getting to know each other. Mostly Pip talks (Hoot only if needed). "
                "Step by step: name, then kinder or school, then something they like. Pip shares a little about "
                "itself too, so it feels like two kids chatting.\n")
        if can_finish or last_chance:
            task += ("Now Pip suggests asking Hoot about something, because Hoot knows lots of things, and asks the kid "
                     "what they'd like to ask Hoot about. When the kid has chosen a topic (e.g. dinosaurs), set "
                     "phase_done=true and topic, and make the last line Hoot starting on that topic with one simple, "
                     "fun fact and an easy question.\n")
        else:
            task += "phase_done=false.\n"
    else:  # explore
        task = (f"PHASE: chatting about '{s.topic or 'a topic the kid picks'}' together. This is a friendly chat, NOT a lesson "
                "or a quiz. Hoot shares one small interesting thing that connects to what the kid just said, and asks "
                "what they think, know or like. Pip chimes in like a kid (a reaction, a guess, its own little story or question). "
                "Follow the kid's questions.\n")
        task += ("If the kid has talked about the topic quite a bit, set phase_done=true (the code will move on). "
                 if can_finish else "phase_done=false.\n")
    return (f"{known}\n\nConversation so far:\n{recent_dialogue(s)}\n\n{task}\n{JSON_LINES}")


def hoot_step_prompt(s: Session) -> str:
    k = s.phase.key
    if k == "plan":
        task = ("Help them shape a tiny talk, one step at a time: first how to start (e.g. 'Hi everyone, today I'm "
                "going to tell you about...'), then one or two things to say. When they have a start and at least "
                "one thing to say, set advance=true and say something encouraging (don't introduce the stage).")
    elif k == "stage":
        task = ("The kid is supposed to give their talk now. Did they actually say at least one sentence of a talk "
                "to the crew? If YES: react like the crew loved it, mention exactly one thing they really said; "
                "gave_talk=true. If NO (e.g. 'What can I say?', shy, or something else): kindly give them the exact first "
                "sentence to say, based on what they planned, and ask them to try; gave_talk=false. "
                "Never pretend they said something they didn't.")
    else:
        task = "They just answered Pip's question. React warmly in one short sentence. advance=true."
    return (f"Kid's first name: {s.kid_name or 'unknown'}. Topic: {s.topic}.\n\n"
            f"Conversation so far:\n{recent_dialogue(s)}\n\n{task}\n\n"
            'Reply ONLY with JSON: {"say": "...", "advance": true or false, "gave_talk": true or false}')


def goodbye_prompt(s: Session) -> str:
    return (f"Kid's first name: {s.kid_name or 'unknown'}.\n\nConversation so far:\n{recent_dialogue(s, 8)}\n\n"
            "PHASE: saying goodbye. First respond properly to what the kid just said (if they asked something, answer it "
            "in a few words). Then gently invite them to say goodbye to Pip. Max 2 short lines.\n"
            'Reply ONLY with JSON: {"lines": [{"who": "pip" or "hoot", "say": "..."}]}')


def friend_question_prompt(s: Session) -> str:
    return (f"Conversation so far:\n{recent_dialogue(s, 6)}\n\n"
            f"You are Pip, a {s.age}-year-old bunny, sitting in the audience. The kid just gave a short talk about "
            f"{s.topic or 'their favourite thing'}. Say a short genuine reaction and ask ONE easy question a real "
            f"{s.age}-year-old would ask. Max 18 words.\n"
            'Reply ONLY with JSON: {"say": "..."}')


def feedback_prompt(s: Session) -> str:
    return (f"Conversation today:\n{recent_dialogue(s, 60)}\n\n"
            f"As Hoot, wrap up for a {s.age}-year-old in 3 short sentences. Only mention things the kid REALLY said "
            "in the conversation above. Never invent anything. No 'you're a confident speaker' clichés.\n"
            "1) one specific thing they did well talking with Pip,\n"
            "2) one specific thing they did well in their talk,\n"
            f"3) a mission: this week, say hi to someone at {'kinder' if s.age <= 5 else 'school'} and tell them "
            f"about {s.topic or 'something you love'}, then ask them a question back.\n"
            "Max 55 words. Warm, not gushing.\n"
            'Reply ONLY with JSON: {"say": "...", "mission": "the mission in one short sentence, for the parent screen"}')
