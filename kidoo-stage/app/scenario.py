"""Kidoo Stage — a classroom practice session led by a teacher.

Characters
  Miss Lily — the class teacher (adult woman voice). She LEADS the session: welcomes, sets up each
              activity, invites turns ("Pip, ask Archie..."), gently corrects, wraps up.
  Pip       — a classmate the same age as the child (child voice). Chats like a real kid.

A session is made of rounds. Each round = a chat with Pip, then a short talk to the class.
After each round Miss Lily asks the child: keep going, or is that enough for today?
The code decides the phase (the cage); the AI writes short natural lines inside it.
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
    max_turns: dict


PHASES = {
    "meet": Phase("meet", "say hello and get to know each other (first name, kinder or school, what they like)",
                  {5: 2, 7: 2}, {5: 5, 7: 5}),
    "chat": Phase("chat", "a real back-and-forth chat between the kid and Pip about something the kid likes",
                  {5: 4, 7: 4}, {5: 6, 7: 7}),
    "plan": Phase("plan", "get ready for a short talk to the class: a first sentence and one or two things to say",
                  {5: 1, 7: 1}, {5: 3, 7: 3}),
    "stage": Phase("stage", "give the short talk to the class", {5: 1, 7: 1}, {5: 3, 7: 3}),
    "question": Phase("question", "answer Pip's question about the talk", {5: 1, 7: 1}, {5: 1, 7: 1}),
    "checkin": Phase("checkin", "decide: keep going or finish for today", {5: 1, 7: 1}, {5: 2, 7: 2}),
    "goodbye": Phase("goodbye", "say goodbye", {5: 1, 7: 1}, {5: 3, 7: 3}),
}

OPENING = [
    (COACH, "Good morning! I'm Miss Lily, the teacher. This is Pip. Pip is new in our class today."),
    (COACH, "Pip, why don't you say hi?"),
    (FRIEND, "Hi! I'm Pip. What's your name?"),
]


def band(age: int) -> int:
    return 5 if age <= 5 else 7


def line_words(age: int) -> int:
    """Max words per spoken line: one small step at a time."""
    return 15 if age <= 5 else 20


CORRECTION_GAP = 3

SKILLS = ["starting a conversation", "asking Pip a question", "giving a full answer", "taking turns and reacting to Pip"]
SKILL_KEYS = ["started_conversation", "asked_question", "full_answer", "reacted_to_pip"]

# Round 1: the kid picks the topic. Later rounds: Miss Lily suggests a real classroom topic.
TOPICS = [
    ("the weekend", "What did you do on the weekend?"),
    ("favourite food", "What's your favourite food?"),
    ("playing outside", "What do you like playing outside?"),
    ("animals", "What's your favourite animal?"),
    ("favourite shows and books", "What's your favourite show or book?"),
    ("the beach", "Do you like going to the beach?"),
    ("growing up", "What do you want to be when you grow up?"),
]


def talk_goal(s) -> str:
    n = min(1 + s.round, 4)          # round 1: 2 sentences, round 2: 3, round 3+: 4
    parts = {2: "2 sentences: say hello, then one thing about it",
             3: "3 sentences: say hello, then two things about it",
             4: "4 sentences: say hello, two things about it, and a finishing line like 'That's my talk, thank you!'"}
    return parts[n]      # gentle corrections at most once every 3 kid turns
WRAP_WARNING_SECONDS = 120

# ---------- Picture library: safe, built in, shown on screen when the topic comes up ----------
PICTURES = {
    "dinosaur": ("🦕", "Dinosaur"), "t-rex": ("🦖", "T. rex"), "dragon": ("🐉", "Dragon"),
    "dog": ("🐶", "Dog"), "cat": ("🐱", "Cat"), "rabbit": ("🐰", "Rabbit"), "horse": ("🐴", "Horse"),
    "kangaroo": ("🦘", "Kangaroo"), "koala": ("🐨", "Koala"), "lion": ("🦁", "Lion"), "tiger": ("🐯", "Tiger"),
    "elephant": ("🐘", "Elephant"), "monkey": ("🐵", "Monkey"), "bear": ("🐻", "Bear"), "panda": ("🐼", "Panda"),
    "penguin": ("🐧", "Penguin"), "shark": ("🦈", "Shark"), "whale": ("🐳", "Whale"), "dolphin": ("🐬", "Dolphin"),
    "fish": ("🐠", "Fish"), "octopus": ("🐙", "Octopus"), "turtle": ("🐢", "Turtle"), "snake": ("🐍", "Snake"),
    "frog": ("🐸", "Frog"), "bird": ("🐦", "Bird"), "owl": ("🦉", "Owl"), "butterfly": ("🦋", "Butterfly"),
    "bee": ("🐝", "Bee"), "spider": ("🕷️", "Spider"), "unicorn": ("🦄", "Unicorn"), "farm": ("🐄", "Farm"),
    "space": ("🚀", "Space"), "rocket": ("🚀", "Rocket"), "moon": ("🌙", "Moon"), "sun": ("☀️", "Sun"),
    "stars": ("⭐", "Stars"), "planet": ("🪐", "Planet"), "earth": ("🌍", "Earth"), "astronaut": ("👩‍🚀", "Astronaut"),
    "rainbow": ("🌈", "Rainbow"), "rain": ("🌧️", "Rain"), "snow": ("❄️", "Snow"), "volcano": ("🌋", "Volcano"),
    "beach": ("🏖️", "Beach"), "tree": ("🌳", "Tree"), "flower": ("🌻", "Flower"), "park": ("🛝", "Playground"),
    "soccer": ("⚽", "Soccer"), "footy": ("🏉", "Footy"), "basketball": ("🏀", "Basketball"), "cricket": ("🏏", "Cricket"),
    "tennis": ("🎾", "Tennis"), "swimming": ("🏊", "Swimming"), "bike": ("🚲", "Bike"), "scooter": ("🛴", "Scooter"),
    "car": ("🚗", "Car"), "truck": ("🚚", "Truck"), "train": ("🚂", "Train"), "plane": ("✈️", "Plane"),
    "boat": ("⛵", "Boat"), "fire truck": ("🚒", "Fire truck"), "police car": ("🚓", "Police car"),
    "robot": ("🤖", "Robot"), "lego": ("🧱", "Blocks"), "game": ("🎮", "Video game"), "puzzle": ("🧩", "Puzzle"),
    "drawing": ("🎨", "Drawing"), "music": ("🎵", "Music"), "guitar": ("🎸", "Guitar"), "piano": ("🎹", "Piano"),
    "dance": ("💃", "Dancing"), "book": ("📚", "Books"), "reading": ("📖", "Reading"), "school": ("🏫", "School"),
    "birthday": ("🎂", "Birthday"), "ice cream": ("🍦", "Ice cream"), "pizza": ("🍕", "Pizza"), "apple": ("🍎", "Apple"),
    "banana": ("🍌", "Banana"), "carrot": ("🥕", "Carrot"), "biscuit": ("🍪", "Biscuit"), "chips": ("🍟", "Chips"),
    "cake": ("🍰", "Cake"), "watermelon": ("🍉", "Watermelon"), "strawberry": ("🍓", "Strawberry"),
    "superhero": ("🦸", "Superhero"), "princess": ("👸", "Princess"), "pirate": ("🏴‍☠️", "Pirate"),
}

RETRY_LINE = "Sorry, I didn't quite hear that. Can you say it again?"
FALLBACK = (COACH, "That's interesting! Can you tell us a bit more?")
REDIRECT_LINE = "Hmm, that's a good one to ask a grown-up at home. Let's keep going!"
UNSAFE_LINE = "Let's use kind words in our class. Let's keep going!"
DISTRESS_LINE = ("Thank you for telling me that. It sounds really important. "
                 "Let's stop here so you can go and talk to a grown-up you trust, okay?")
CLOSING_LINE = "See you next time{name_space}! Bye!"

DIRECTOR = """You write the next lines in a practice session in a primary-school classroom in Australia.
The kid is {age} years old and speaks English as their everyday language (NOT a learner).

Characters:
- Miss Lily: the class teacher. A warm, calm, switched-on kinder/prep teacher. SHE LEADS THE SESSION:
  she sets up each activity, invites turns ("Pip, why don't you ask {name_or_them} about it?",
  "{name_or_kid}, can you ask Pip a question?"), keeps things moving, praises specifically, and helps when the kid is stuck.
- Pip: a {pip_gender} in the class, also {age}. Friendly, excited, a bit silly. Talks like a real Aussie {age}-year-old.
  Pip REACTS to what the kid says and connects ("Me too! I go to kinder too!"), answers the kid's questions,
  and shares little things about {pip_his} own life only when it fits. Refer to Pip as "{pip_he}".

How to talk (very important):
- The FIRST line must respond directly to what the kid just said. If the kid asked Pip something, PIP answers it.
  If they asked Miss Lily, MISS LILY answers. Never ignore the kid or change the subject.
- At most 2 lines per turn, each max {line_words} words. One idea per line. The LAST line asks the kid ONE clear,
  easy question or gives one clear invitation.
- Never repeat a line that was already said. If the kid says something unexpected, respond to it.
- Speech recognition makes mistakes. If a word looks strange or you don't recognise it (e.g. a dinosaur name you
  don't know), kindly check: "Did you say Titanosaurus?" NEVER invent facts about something you're not sure exists.
- Voice only: the kid cannot see, point at, read or write. Never ask them to.
- Plain, concrete words. No flowery metaphors, no random "Did you know" facts.
- Natural Aussie English, real words, no baby talk.
- English only. If the kid uses another language, or gets stuck, Miss Lily kindly gives them a short English
  sentence they could say and invites them to try it.

Skills we practise (Miss Lily keeps nudging these, one at a time):
1. starting a conversation (saying hi, introducing yourself, starting a topic),
2. asking the other person a question,
3. giving a full answer instead of one word,
4. taking turns: listening to Pip and reacting to what Pip said.
This round's main focus: {focus}.

Rules you always follow:
- You may use the kid's first name. Never ask for their surname, which school, where they live, phone numbers or family details.
- Never say "best friend", never mention secrets, never say "I love you".
- If asked whether you're real: be honest, you're computer characters.
- Kid-friendly facts only; anything scary stays at kid level.
"""

JSON_SPEC = ('Reply ONLY with JSON: {"lines": [{"who": "teacher" or "pip", "say": "..."}], '
             '"phase_done": true or false, "topic": "short topic or null", "kid_name": "first name or null", '
             '"corrected": true or false, "picture": "one word from the PICTURE LIST or null", '
             '"gave_talk": true or false, "keep_going": true, false or null, '
             '"kid_skills": ["any of: started_conversation, asked_question, full_answer, reacted_to_pip — only what the kid did in their LAST message"]}')


@dataclass
class Session:
    id: str
    age: int
    started: float
    minutes: int = 15
    gender: str = "girl"                             # the child's gender → Pip is the same
    phase_key: str = "meet"
    turns_in_phase: int = 0
    total_turns: int = 0
    round: int = 1
    topic: Optional[str] = None
    kid_name: Optional[str] = None                   # first name only, memory only
    transcript: list = field(default_factory=list)   # [(speaker, text)] — memory only
    ended: bool = False
    end_reason: Optional[str] = None
    mission: Optional[str] = None
    last_correction_turn: int = -99
    last_picture: Optional[str] = None
    wrapping_up: bool = False
    warned: bool = False
    talks: int = 0
    pip_question: str = "What do you like doing?"
    timings: list = field(default_factory=list)
    name_cue_sent: bool = False
    home_tip: Optional[str] = None
    skills: dict = field(default_factory=lambda: {k: 0 for k in SKILL_KEYS})
    models: dict = field(default_factory=dict)

    @property
    def phase(self) -> Phase:
        return PHASES[self.phase_key]


def min_turns(s: Session) -> int:
    return s.phase.min_turns[band(s.age)]


def max_turns(s: Session) -> int:
    return s.phase.max_turns[band(s.age)]


def recent_dialogue(s: Session, n: int = 16) -> str:
    who = {"child": "Kid", COACH: TEACHER_NAME, FRIEND: "Pip"}
    return "\n".join(f"{who.get(sp, sp)}: {t}" for sp, t in s.transcript[-n:])


def system_prompt(s: Session) -> str:
    boy = s.gender == "boy"
    return DIRECTOR.format(age=s.age, line_words=line_words(s.age),
                           name_or_them=s.kid_name or "them", name_or_kid=s.kid_name or "Kid",
                           pip_gender="boy" if boy else "girl", pip_he="he" if boy else "she",
                           pip_his="his" if boy else "her", focus=SKILLS[(s.round - 1) % len(SKILLS)])


def phase_task(s: Session) -> str:
    k = s.phase_key
    can_finish = s.turns_in_phase >= min_turns(s)
    name = s.kid_name or "the kid"
    if k == "meet":
        t = ("PHASE: getting to know each other. Pip and the kid chat (name, kinder or school, something they like); "
             "Miss Lily guides gently. ")
        t += ("When you know their name and something they like, set phase_done=true and topic to the thing they like "
              "(e.g. 'dinosaurs'), and make the last line Miss Lily announcing chat time: Pip and the kid will chat about it."
              if can_finish else "phase_done=false.")
    elif k == "chat":
        t = (f"PHASE: chat time (round {s.round}). Topic: {s.topic or 'something the kid likes — find out first'}. "
             f"A real back-and-forth between {name} and Pip. Miss Lily leads: she invites the kid to ask Pip questions "
             "and to say a bit more, and gives short specific praise when the kid asks a question or shares an idea. ")
        t += ("If they've chatted enough about the topic, set phase_done=true and make the last line Miss Lily saying "
              "it's talk time soon (don't start the talk yet)." if can_finish else "phase_done=false.")
    elif k == "plan":
        t = (f"PHASE: getting ready for a short talk to the class about {s.topic}. Goal this time: {talk_goal(s)}. "
             "Miss Lily helps step by step, one part at a time, starting with 'Hi everyone, today I'm going to tell you "
             "about...'. When they have the parts ready, set phase_done=true and finish encouragingly "
             "(don't start the talk yourself).")
    elif k == "stage":
        t = ("PHASE: the kid is giving their talk to the class now. Did the kid actually say at least one sentence of a "
             f"talk? (Goal: {talk_goal(s)}, but any real try counts.) If YES: gave_talk=true; Miss Lily reacts like the class loved it and mentions exactly one thing "
             "they really said. If NO (asked something, shy, talked about something else): gave_talk=false; respond "
             "to what they said, then give them the exact first sentence to say and invite them to try. "
             "Never pretend they said something they didn't.")
    elif k == "question":
        t = "PHASE: the kid just answered Pip's question. Pip reacts in a few words, then Miss Lily says one warm line. phase_done=true."
    elif k == "checkin":
        t = ("PHASE: Miss Lily just asked if they want to keep going or if that's enough for today. "
             "Set keep_going=true if they want to keep going, false if they want to finish, null if unclear "
             "(then Miss Lily asks again simply: 'Do you want to keep going, or stop for today?'). "
             "If they asked something else, answer it first in a few words.")
    else:  # goodbye
        t = ("PHASE: saying goodbye. Respond properly to what the kid said (answer any question in a few words), "
             "then gently invite them to say bye to Pip.")
    return t


def turn_prompt(s: Session, correction_allowed: bool) -> str:
    known = f"Kid's first name: {s.kid_name or 'not told yet'}. Topic: {s.topic or 'not chosen yet'}."
    corr = ("Gentle correction allowed this turn, but ONLY for an important mistake (one that changes the meaning, "
            "or the same mistake again and again). Ignore small slips. If you correct, Miss Lily says the right way "
            "kindly and invites them to say it (e.g. 'We say \"I don't go to school yet.\" Can you say that?'), then "
            "carries on. Set corrected=true only if you did."
            if correction_allowed else "No corrections this turn (corrected=false).")
    pics = ", ".join(PICTURES.keys())
    return (f"{known}\n\nConversation so far:\n{recent_dialogue(s)}\n\n{phase_task(s)}\n\n{corr}\n\n"
            f"PICTURE LIST (set picture only if the kid or a character is talking about one of these right now, "
            f"else null): {pics}\n\n{JSON_SPEC}")


def pip_question_prompt(s: Session) -> str:
    return (f"Conversation so far:\n{recent_dialogue(s, 6)}\n\n"
            f"The kid just finished a short talk about {s.topic} to the class. Pip ({s.age}) puts up a hand and asks "
            f"ONE easy question a real {s.age}-year-old would ask about it, after a short genuine reaction. Max 18 words.\n"
            'Reply ONLY with JSON: {"lines": [{"who": "pip", "say": "..."}]}')


def wrapup_prompt(s: Session) -> str:
    place = "kinder" if s.age <= 5 else "school"
    return (f"Whole session:\n{recent_dialogue(s, 80)}\n\n"
            f"Miss Lily wraps up for a {s.age}-year-old in 3 short sentences. Only mention things the kid REALLY said "
            "or did above; never invent anything; no clichés like 'you're a confident speaker'.\n"
            "1) one specific thing they did well chatting with Pip,\n"
            "2) one specific thing they did well in their talk (or, if they didn't give one, something brave they tried),\n"
            f"3) a mission for this week: say hi to someone at {place}, tell them about {s.topic or 'something you love'}, "
            "and ask them a question back.\nMax 55 words.\n"
            'Reply ONLY with JSON: {"say": "...", "mission": "the mission in one short sentence, for the parent screen", '
            '"home_tip": "one short, practical tip for the PARENT to practise at home, based on what you saw today"}')


# Lines said by the code when a phase starts ({name_comma}, {name_space}, {topic} are filled in).
PHASE_OPENERS = {
    "plan": [(COACH, "Now it's talk time! {name_comma}you're going to tell the class about {topic}. This time, try {goal}. How would you like to start?")],
    "stage": [(COACH, "Everyone's sitting on the mat, ready to listen. Take a big breath. Off you go!")],
    "checkin": [(COACH, "{name_comma}you did some great work. Do you want to keep going, or is that enough for today?")],
    "chat_again": [(COACH, "Yay, let's keep going! Pip, why don't you ask {name_or_them} what else they like?"),
                   (FRIEND, "What else do you like doing?")],
    "new_topic": [(COACH, "Yay, let's keep going! This time let's chat about {topic}. Pip, do you want to start?"),
                  (FRIEND, "{pip_question}")],
    "sticker": [(COACH, "And you've earned a sticker for today! Have a look.")],
    "goodbye": [(FRIEND, "Bye{name_space}! That was fun. Will you come and play again?")],
    "time_warning": [(COACH, "We've only got a couple of minutes left, so let's finish up soon.")],
}
