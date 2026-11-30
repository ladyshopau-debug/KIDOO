"""Text-to-speech with edge-tts (free, unofficial — fine for a private test)."""
import base64
import edge_tts
from . import config
from .scenario import FRIEND

# Natural pace; a touch calmer for 5-year-olds (like a kinder teacher), never slow ESL-style.
RATES = {
    (5, "coach"): "-8%", (5, "friend"): "+0%",
    (7, "coach"): "+0%", (7, "friend"): "+5%",
}


async def speak(text: str, speaker: str, age: int = 7) -> str:
    """Returns base64 MP3 (played in an HTML5 <audio>, which works in Android Chrome)."""
    voice = config.FRIEND_VOICE if speaker == FRIEND else config.COACH_VOICE
    rate = RATES.get((5 if age <= 5 else 7, "friend" if speaker == FRIEND else "coach"), "+0%")
    comm = edge_tts.Communicate(text, voice, rate=rate)
    audio = bytearray()
    async for chunk in comm.stream():
        if chunk["type"] == "audio":
            audio.extend(chunk["data"])
    return base64.b64encode(bytes(audio)).decode()
