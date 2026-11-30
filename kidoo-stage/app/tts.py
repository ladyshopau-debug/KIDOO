"""Text-to-speech with edge-tts (free, unofficial — fine for a private test)."""
import base64
import edge_tts
from . import config
from .scenario import FRIEND

# Normal speaking pace: these are native English speakers.
VOICE_SETTINGS = {
    "coach": {"rate": "+0%", "pitch": "+0Hz"},
    "friend": {"rate": "+5%", "pitch": "+0Hz"},
}


async def speak(text: str, speaker: str) -> str:
    """Returns base64 MP3 (played in an HTML5 <audio>, which works in Android Chrome)."""
    voice = config.FRIEND_VOICE if speaker == FRIEND else config.COACH_VOICE
    s = VOICE_SETTINGS.get(speaker, VOICE_SETTINGS["coach"])
    comm = edge_tts.Communicate(text, voice, rate=s["rate"], pitch=s["pitch"])
    audio = bytearray()
    async for chunk in comm.stream():
        if chunk["type"] == "audio":
            audio.extend(chunk["data"])
    return base64.b64encode(bytes(audio)).decode()
