"""Settings, read from environment variables (Hugging Face Space → Settings → Secrets)."""
import os

GROQ_API_KEY = os.environ.get("GROQ_API_KEY", "")
APP_PASSWORD = os.environ.get("APP_PASSWORD", "")  # shared only with the two families

# Models — check https://console.groq.com/docs/models if one is retired.
CHAT_MODEL = os.environ.get("CHAT_MODEL", "openai/gpt-oss-120b")      # Miss Lily & Pip
BACKUP_MODEL = os.environ.get("BACKUP_MODEL", "llama-3.3-70b-versatile")  # used if the main one fails
FAST_MODEL = os.environ.get("FAST_MODEL", "llama-3.3-70b-versatile")      # safety classifier
TEXT_TEST_MODE = os.environ.get("TEXT_TEST_MODE", "1") == "1"            # grown-ups can type instead of talk
STT_MODEL = os.environ.get("STT_MODEL", "whisper-large-v3-turbo")

# Voices (edge-tts). Coach = warm adult (Australian). Friend = child voice.
COACH_VOICE = os.environ.get("COACH_VOICE", "en-AU-NatashaNeural")
FRIEND_VOICE = os.environ.get("FRIEND_VOICE", "en-US-AnaNeural")  # child voice; alt: en-GB-MaisieNeural

# Session length cap (minutes) by age. A full session is usually ~15-22 turns.
SESSION_MINUTES_5 = int(os.environ.get("SESSION_MINUTES_5", "15"))
SESSION_MINUTES_7 = int(os.environ.get("SESSION_MINUTES_7", "20"))


def session_minutes(age: int) -> int:
    return SESSION_MINUTES_5 if age <= 5 else SESSION_MINUTES_7
