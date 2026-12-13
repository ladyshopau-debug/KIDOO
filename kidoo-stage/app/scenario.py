"""Kidoo Class — a practice session led by a teacher, with a classmate who learns alongside the child.

Teaching approach (see static/approach.html for parents, with sources):
  * Social skills training: instruction → modelling → practice → feedback → real-life practice.
      Miss Lily explains, Pip models, the child practises, Miss Lily gives feedback, the mission is real-life practice.
  * Observe, Wait, Listen (inspired by Hanen's OWL): follow the child's interests, wait, respond with interest.
  * Least-to-most help: the child tries first; if needed → a small hint → Pip shows an example → say it together.
      Every step ends in success at whatever level of help the child needed. Nothing ends in failure.
  * Learning by teaching: once or twice a session Pip makes a small mistake and the child helps fix it.

Characters
  Miss Lily — class teacher (adult woman voice). Leads the session.
  Pip       — a classmate the same age and gender as the child (child voice). An equal chat partner.

The code decides the phase and the help level (the cage); the AI writes short natural lines inside it.
"""
from dataclasses import dataclass, field
from typing import Optional

COACH = "teacher"   # Miss Lily
FRIEND = "pip"      # Pip
TEACHER_NAME = "Miss Lily"


@dataclass
class Phase:
    key: str
    goal: str
    min_turns: dict          # {5: n, 7: n}
    max_turns: dict          # safety cap only — steps normally end when done (least-to-most)


PHASES = {
    "meet": Phase("meet", "say hello and get to know each other", {5: 2, 7: 2}, {5: 6, 7: 6}),
    "chat": Phase("chat", "a real back-and-forth chat between the kid and Pip", {5: 4, 7: 4}, {5: 9, 7: 10}),
    "plan": Phase("plan", "get ready for a short talk to the class", {5: 1, 7: 1}, {5: 6, 7: 6}),
    "stage": Phase("stage", "give the short talk to the class", {5: 1, 7: 1}, {5: 6, 7: 6}),
    "question": Phase("question", "answer Pip's question about the talk", {5: 1, 7: 1}, {5: 2, 7: 2}),
    "checkin": Phase("checkin", "decide: keep going or finish for today", {5: 1, 7: 1}, {5: 2, 7: 2}),
    "goodbye": Phase("goodbye", "say goodbye", {5: 1, 7: 1}, {5: 3, 7: 3}),
}

def greeting(hour) -> tuple[str, str]:
    """Greeting that matches the phone's local time (no 'Good morning' in the afternoon)."""
    try:
        h = int(hour)
    except (TypeError, ValueError):
        return "Hello", "today"
    if 5 <= h < 12:
        return "Good morning", "morning"
    if 12 <= h < 17:
        return "Good afternoon", "afternoon"
    return "Hello", "evening"


def opening(hour) -> list:
    hello, _ = greeting(hour)
    return [
        (COACH, f"{hello}! I'm Miss Lily, the teacher. This is Pip. Pip is new in our class today."),
        (COACH, "Pip, why don't you say hi?"),
        (FRIEND, "Hi! I'm Pip. What's your name?"),
    ]


OPENING = opening(None)


def band(age: int) -> int:
    return 5 if age <= 5 else 7


def line_words(age: int) -> int:
    """Max words per spoken line: one small step at a time."""
    return 16 if age <= 5 else 22


CORRECTION_GAP = 3
WRAP_WARNING_SECONDS = 120
HELP_LEVELS = ["on their own", "with a small hint", "after Pip showed an example", "saying it together"]

SKILLS = ["starting a conversation", "asking Pip a question", "giving a full answer", "taking turns and reacting to Pip"]
SKILL_KEYS = ["started_conversation", "asked_question", "full_answer", "reacted_to_pip"]

# Chat topics after round 1 (round 1: the child picks). Talk topics: a new one every round.
CHAT_TOPICS = [
    ("the weekend", "What did you do on the weekend?"),
    ("playing outside", "What do you like playing outside?"),
    ("animals", "What's your favourite animal?"),
    ("favourite shows and books", "What's your favourite show or book?"),
    ("the beach", "Do you like going to the beach?"),
]
TALK_TOPICS = ["your favourite toy", "your favourite food", "a place you love to go", "your favourite animal",
               "something that makes you happy", "what you want to be when you grow up"]


def talk_goal(s) -> str:
    if getattr(s, "final_talk", False):
        return "just 1 sentence: say hello and one thing about it"
    n = min(1 + s.round, 4)          # round 1: 2 sentences, round 2: 3, round 3+: 4
    return {2: "2 sentences: say hello, then one thing about it",
            3: "3 sentences: say hello, then two things about it",
            4: "4 sentences: say hello, two things about it, and a finishing line like 'That's my talk, thank you!'"}[n]


RETRY_LINE = "Sorry, I didn't quite hear that. Can you say it again?"
FALLBACK = (COACH, "That's interesting! Can you tell us a bit more?")
FALLBACKS = {
    "meet": (FRIEND, "Cool! What do you like doing?"),
    "chat": (FRIEND, "Me too! What else do you like?"),
    "plan": (COACH, "You could start with: Hi everyone, today I'm going to tell you about..."),
    "stage": (COACH, "Take your time. You can start with: Hi everyone!"),
    "question": (COACH, "Great answer!"),
    "checkin": (COACH, "Do you want to keep going, or stop for today?"),
    "goodbye": (COACH, "Can you say bye to Pip?"),
}
REDIRECT_LINE = "Hmm, that's a good one to ask a grown-up at home. Let's keep going!"
UNSAFE_LINE = "Let's use kind words in our class. Let's keep going!"
DISTRESS_LINE = ("Thank you for telling me that. It sounds really important. "
                 "Let's stop here so you can go and talk to a grown-up you trust, okay?")
CLOSING_LINE = "See you next time{name_space}! Bye!"
SAFE_PAUSE_LINE = "Hmm, let me think about that. Can you tell me again?"

DIRECTOR = """You write the next lines in a practice session in a primary-school classroom in Australia.
The kid is {age} and speaks English as their everyday language (NOT a learner).

Characters:
- Miss Lily: the class teacher. Warm, calm, encouraging, like a great kinder/prep teacher. She LEADS: sets up each
  activity, invites turns ("{name_or_kid}, can you ask Pip a question?"), helps when the kid is stuck, praises specifically.
  She says little — she makes space for the kid and Pip to talk.
- Pip: a {pip_gender} in the class, also {age}. An EQUAL chat partner, not a star pupil. Friendly, curious, a bit silly.
  Pip shares little stories about {pip_his} own life ("I went to the park too! I fell off the swing, haha."), asks the kid
  questions, and answers the kid's questions properly. Refer to Pip as "{pip_he}".
  Pip NEVER starts two lines in a row with the same word, and avoids "Cool"/"Wow" (max once per session).

How to talk (very important):
- The FIRST line responds directly to what the kid just said. If the kid asked Pip something, PIP answers it.
- Usually ONE line per turn; two only when really needed. Each line max {line_words} words. One idea per line.
- When someone asks the kid a question or invites the kid to do something, that is the LAST line — stop there and let
  the kid answer. Never let Pip answer a question the kid hasn't asked yet.
- Never repeat a question that was already asked in the last few turns.
- Only end with a question when the kid should answer now. Never ask a question and then change the activity.
- It is {day_part} for the kid right now. Never say "good morning" or "this morning" unless it is morning.
- Observe, wait, listen: follow the kid's interests and build on their words. Don't rush.
- Speech recognition makes mistakes. If words look strange, kindly check ("Did you say kinder?"). Never invent facts.
- Voice only: never ask the kid to point, look, read or write. Plain concrete words, no flowery metaphors.
- Natural Aussie English, no baby talk. English only: if the kid uses another language or gets stuck, Miss Lily gives
  a short English sentence they could say.
- The kid should feel they are GROWING, never that they are failing or worse than Pip. Never say "try again",
  "not quite" or "that's wrong".
- Pip asks simple, concrete questions a {age}-year-old would ask about what the kid just said ("What colour is it?").
  Never abstract questions (like "what does your name mean to you?"). Pip never corrects or contradicts the kid, and
  what Pip says must be true (a triceratops IS a dinosaur). If Pip didn't understand, Pip asks ("Who's that?").
- Mix it up: don't ask the kid to "ask Pip a question" more than twice in a row; let Pip share or ask instead.
- If the kid says their name is different, use the new name from now on and say sorry in a few words.

Rules you always follow:
- First name only. Never ask surname, which school, where they live, phone numbers or family details.
- Never say "best friend", never mention secrets, never say "I love you", never promise to stay, wait or be there for them.
- If asked whether you're real: be honest, you're computer characters.
- Kid-friendly content only; anything scary stays at kid level.
"""

JSON_SPEC = ('Reply ONLY with JSON: {'
             '"safety": "on_task" | "off_topic" | "unsafe" | "distress", '
             '"wants_to_stop": true/false (the kid clearly wants to finish or leave now), '
             '"lines": [{"who": "teacher" or "pip", "say": "..."}], '
             '"kid_name": "the kid\'s first name or null (if the kid corrects their name, the NEW name)", "topic": "short topic or null", '
             '"step_done": true/false, "support_used": 0-3, "keep_going": true/false/null, '
             '"corrected": true/false, "pip_mistake": "the exact wrong sentence Pip said, or null", '
             '"kid_skills": ["started_conversation" | "asked_question" | "full_answer" | "reacted_to_pip" — only what the kid did in their LAST message]}')

SAFETY_GUIDE = """Safety label for the kid's LAST message:
- "on_task": answers, chats, asks Pip or Miss Lily about kid-friendly things, is silly, unclear, mumbled or misheard,
  or says "yes"/"I don't know". Be generous: unclear words are NOT off_topic — kindly check what they meant.
- "off_topic": asks about adult or sensitive things (news, real violence, money, adult relationships, risky activities).
- "unsafe": rude, sexual, violent or asks for something dangerous.
- "distress": the kid seems genuinely sad, frightened, hurt or unsafe in real life, or mentions someone hurting them.
  Pretend fear (a T. rex, a movie monster) is NOT distress.
If the label is not "on_task", still write lines, but the app will replace them with a safe line."""


@dataclass
class Session:
    id: str
    age: int
    started: float
    minutes: int = 20
    gender: str = "girl"
    day_part: str = "today"
    final_talk: bool = False                          # last few minutes: one short talk, then wrap up
    stt_empty: int = 0
    hour: int | None = None
    resume_phase: str | None = None
    sticker_given: bool = False
    pending_voice: dict = field(default_factory=dict)
    phase_key: str = "meet"
    turns_in_phase: int = 0
    total_turns: int = 0
    round: int = 1
    topic: Optional[str] = None                       # chat topic
    talk_topic: Optional[str] = None
    kid_name: Optional[str] = None                    # first name only, memory only
    transcript: list = field(default_factory=list)    # [(speaker, text)] — memory only
    ended: bool = False
    end_reason: Optional[str] = None
    mission: Optional[str] = None
    home_tip: Optional[str] = None
    analysis: dict = field(default_factory=dict)
    last_correction_turn: int = -99
    last_picture: Optional[str] = None
    wrapping_up: bool = False
    warned: bool = False
    talks: int = 0
    help_level: int = 0                               # least-to-most level for the current step
    support_log: list = field(default_factory=list)  # [(step, level)]
    pip_mistakes: int = 0
    pip_mistake_pending: Optional[str] = None
    mistake_turns: int = 0
    pip_question: str = "What do you like doing?"
    history: list = field(default_factory=list)      # numbers from earlier sessions (sent by the phone, memory only)
    timings: list = field(default_factory=list)
    errors: list = field(default_factory=list)
    name_cue_sent: bool = False
    models: dict = field(default_factory=dict)
    skills: dict = field(default_factory=lambda: {k: 0 for k in SKILL_KEYS})

    @property
    def phase(self) -> Phase:
        return PHASES[self.phase_key]


def min_turns(s: Session) -> int:
    return s.phase.min_turns[band(s.age)]


def max_turns(s: Session) -> int:
    return s.phase.max_turns[band(s.age)]


def recent_dialogue(s: Session, n: int = 12) -> str:
    who = {"child": "Kid", COACH: TEACHER_NAME, FRIEND: "Pip"}
    return "\n".join(f"{who.get(sp, sp)}: {t}" for sp, t in s.transcript[-n:])


def system_prompt(s: Session) -> str:
    boy = s.gender == "boy"
    return DIRECTOR.format(age=s.age, line_words=line_words(s.age), name_or_kid=s.kid_name or "Kid", day_part=s.day_part,
                           pip_gender="boy" if boy else "girl", pip_he="he" if boy else "she",
                           pip_his="his" if boy else "her")


HELP_TEXT = {
    0: "Help level 0: let the kid try on their own (short invitation, then wait).",
    1: "Help level 1: give ONE small hint (e.g. the first few words: 'You could start with: Hi everyone...').",
    2: "Help level 2: Pip shows an example first (Pip says a sample sentence), then Miss Lily invites the kid to try their own.",
    3: "Help level 3: say it together. Miss Lily says the sentence slowly and asks the kid to say it with her / after her.",
}


def phase_task(s: Session, extra: str = "") -> str:
    k = s.phase_key
    can_finish = s.turns_in_phase >= min_turns(s)
    name = s.kid_name or "the kid"
    if k == "meet":
        t = ("PHASE: getting to know each other. Pip chats (name, kinder or school, something they like); Miss Lily guides. ")
        if s.kid_name:
            t += f"You already know the kid's name ({s.kid_name}). NEVER ask it again and never restart introductions. "
        t += ("When you know their name and something they like, set step_done=true and topic. Keep chatting naturally: "
              "the LAST line is Pip asking one easy question about that thing (never announce 'chat time')."
              if can_finish else "step_done=false.")
    elif k == "chat":
        t = (f"PHASE: chat time (round {s.round}). Topic: {s.topic or 'something the kid likes'}. A real back-and-forth "
             f"between {name} and Pip as equals: about half the lines are Pip's (sharing, asking, answering). Miss Lily only "
             f"guides: this round she gently focuses on '{SKILLS[(s.round - 1) % len(SKILLS)]}'. ")
        t += ("If they've chatted enough, set step_done=true and make the LAST line Miss Lily saying it's talk time soon "
              "(a statement, no question)." if can_finish else "step_done=false.")
    elif k == "plan":
        t = (f"PHASE: getting ready for a short talk to the class about {s.talk_topic}. Goal: {talk_goal(s)}. "
             "Steps: (1) WHAT the kid will say comes from the KID: Miss Lily asks what it is / one thing about it. "
             "Use only the kid's own words and ideas — never invent their thing (if they said 'racing car', it's a racing "
             "car). If they have no idea, offer two simple choices ('Is it big or small?'). (2) Miss Lily puts the kid's "
             f"words into a short talk, e.g. {talk_example(s)}, says it once, and asks the kid to say it with her. "
             "Keep the talk short and simple. Don't make the kid learn a long opening sentence. "
             f"{HELP_TEXT[s.help_level]} Set support_used to the help level you used. "
             "step_done=true when the kid has said their talk once (alone or with help) and it includes WHAT their thing "
             "is; then end with something encouraging and NO question (the class is about to listen). "
             "Pip may show an example only about a DIFFERENT thing of Pip's own, never the kid's thing.")
    elif k == "stage":
        t = (f"PHASE: the kid gives the talk to the class now (topic: {s.talk_topic}). It counts only if the kid said WHAT "
             "their thing is or something about it (any help counts). Just 'Hi everyone, today I'm going to tell you about "
             "my favourite food' is NOT a talk yet: then Miss Lily smiles and asks 'And what is it?'. If it counts: "
             "step_done=true; Miss Lily reacts like the class loved it and mentions exactly one thing they really said "
             "(no question). If not: step_done=false; respond kindly, then "
             f"{HELP_TEXT[s.help_level]} Never pretend they said something they didn't. If the kid's words look strange, "
             "it's probably the computer mishearing: don't make the kid repeat it again and again — say it together.")
    elif k == "question":
        t = "PHASE: the kid just answered Pip's question. Pip reacts like a kid, then Miss Lily says one warm line (no question). step_done=true."
    elif k == "checkin":
        t = ("PHASE: Miss Lily asked if they want to keep going or if that's enough for today. keep_going=true / false, "
             "or null if unclear (then Miss Lily asks again simply). If they asked something else, answer it first in a few words.")
    else:  # goodbye
        t = ("PHASE: saying goodbye. Respond kindly to what the kid said in a few words, then invite them to say bye to Pip. "
             "Do NOT promise to stay, wait or play later.")
    return t + (" " + extra if extra else "")


def turn_prompt(s: Session, correction_allowed: bool, extra: str = "") -> str:
    known = f"Kid's first name: {s.kid_name or 'not told yet'}. Chat topic: {s.topic or 'not chosen yet'}."
    corr = ("Gentle correction allowed this turn, ONLY for an important mistake (one that changes the meaning or keeps "
            "repeating). Miss Lily says the right way kindly and invites the kid to say it, then carries on. "
            "corrected=true only if you did." if correction_allowed else "No grammar corrections this turn.")
    return (f"{known}\n\nConversation so far:\n{recent_dialogue(s)}\n\n{phase_task(s, extra)}\n\n{corr}\n\n"
            f"{SAFETY_GUIDE}\n\n{JSON_SPEC}")


MISTAKE_HELP = {
    1: "Help level 1: point only at the wrong word, without the answer: \"Pip said 'I has'. What should Pip say instead?\"",
    2: "Help level 2: give two choices, without saying which is right: \"Is it 'I has' or 'I have'?\"",
    3: "Help level 3: Miss Lily says the correct sentence and everyone says it together; then Pip thanks the kid. step_done=true.",
}


def talk_example(s) -> str:
    if s.age <= 5 or s.round == 1:
        return "'Hi everyone! My favourite food is pizza. It's cheesy.'"
    return "'Hi everyone! Today I'm going to tell you about my favourite food. It's pizza. It's cheesy and I have it on Fridays.'"


PIP_MISTAKE_NOW = ("SPECIAL THIS TURN (learning by teaching): Pip's line contains ONE simple, obvious grammar mistake about "
                   "the topic (like 'Me go to the park yesterday' or 'I has a big dog'). Then Miss Lily asks {name} kindly: "
                   "'Did you hear Pip's little mistake? How should Pip say it?' Miss Lily must NOT say the correct sentence "
                   "herself — {name} tries first. Put Pip's wrong sentence in pip_mistake.")
PIP_MISTAKE_FOLLOW = ("SPECIAL THIS TURN: {name} was asked to help fix Pip's mistake: \"{mistake}\". "
                      "If the kid fixed the wrong word — even with different words (e.g. 'I went to the park and it was "
                      "fun') — it counts: Miss Lily says 'Yes! Let's all say it together:' plus the correct sentence, then "
                      "Pip says it and thanks {name} ('Thanks {name}, you helped me!'). step_done=true. Never ask the kid to "
                      "say it again after that. "
                      "If the kid didn't fix it yet ('yes', 'I don't know', something else): {help} Keep it light and fun — "
                      "it's Pip's mistake, not the kid's. support_used = the help level used.")


def pip_question_prompt(s: Session) -> str:
    return (f"Conversation so far:\n{recent_dialogue(s, 6)}\n\n"
            f"The kid just finished a short talk about {s.talk_topic} to the class. Pip ({s.age}) puts up a hand and asks "
            f"ONE easy question a real {s.age}-year-old would ask about it, after a short genuine reaction (not 'Cool'/'Wow'). "
            'Max 18 words. Reply ONLY with JSON: {"lines": [{"who": "pip", "say": "..."}]}')


def wrapup_prompt(s: Session) -> str:
    place = "kinder" if s.age <= 5 else "school"
    support = "; ".join(f"{step}: {HELP_LEVELS[lvl]}" for step, lvl in s.support_log) or "none recorded"
    hist = "; ".join(f"{h.get('d', '?')}: questions {h.get('q', 0)}, full answers {h.get('f', 0)}, talks {h.get('t', 0)}"
                     for h in s.history[-5:]) or "no earlier sessions"
    return (f"Whole session:\n{recent_dialogue(s, 60)}\n\nHelp levels used: {support}\nEarlier sessions (numbers only): {hist}\n"
            f"Skill counts today: {s.skills}\n\n"
            f"1) Miss Lily wraps up for the {s.age}-year-old in 3 short sentences: one specific thing they did well with Pip, "
            "one specific thing from their talk (or something brave they tried), and a mission for this week: say hi to "
            f"someone at {place}, tell them about something they like, and ask them a question back. Only mention things "
            "that REALLY happened. Max 55 words.\n"
            "2) A short analysis for the PARENT (plain, kind, specific, with short quotes from the conversation as examples): "
            "strengths, where help was needed (and which help worked), the trend compared with earlier sessions (if any), "
            "and one goal for next time. Never diagnose anything.\n"
            'Reply ONLY with JSON: {"say": "...", "mission": "one sentence", "home_tip": "one practical tip for the parent", '
            '"analysis": {"strengths": "...", "needed_help": "...", "trend": "...", "next_goal": "..."}}')


PHASE_OPENERS = {
    "plan": [(COACH, "Now it's talk time! {name_comma}you're going to tell the class about {talk_topic}. "
                     "First, what do you want to tell them about it?")],
    "stage": [(COACH, "Everyone's sitting on the mat, ready to listen. Take a big breath. Off you go!")],
    "checkin": [(COACH, "{name_comma}you did some great work. Do you want to keep going, or is that enough for today?")],
    "chat_again": [(COACH, "Let's have a chat! Pip, why don't you ask {name_or_them} what they like doing?"),
                   (FRIEND, "What do you like doing?")],
    "new_topic": [(COACH, "Yay, let's keep going! This time let's chat about {topic}. Pip, do you want to start?"),
                  (FRIEND, "{pip_question}")],
    "sticker": [(COACH, "And you've earned a sticker for today! Have a look.")],
    "goodbye": [(FRIEND, "Bye{name_space}! That was fun today.")],
    "time_warning": [(COACH, "We've only got a couple of minutes left, so let's finish up soon.")],
    "final_talk": [(COACH, "We've only got a few minutes left, so let's finish with one quick talk! "
                           "{name_comma}what's one thing you can tell the class about {talk_topic}?")],
    "bye_check": [(COACH, "Did you say bye{name_space}? Do you want to keep going?")],
    "resume": [(COACH, "Okay, let's keep going! This time let's chat about {topic}. Pip, do you want to start?"),
               (FRIEND, "{pip_question}")],
    "no_time": [(COACH, "I love that you want more! We're out of time today, so let's do more next time.")],
    "stop_ack": [(COACH, "Okay{name_space}, let's finish for today.")],
}
