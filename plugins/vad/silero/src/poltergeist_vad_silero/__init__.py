"""Voice activity detection with Silero VAD. See docs/architecture/voice.md."""

from collections.abc import Callable

from pydantic import BaseModel, Field
from pysilero_vad import SileroVoiceActivityDetector

from poltergeist_sdk import Plugin, VoiceActivityDetector


class SileroConfig(BaseModel):
    threshold: float = Field(
        default=0.5, ge=0, le=1, description="Speech probability that counts as speech"
    )


plugin = Plugin("silero", config=SileroConfig)


@plugin.provider
def voice_activity_detector(config: SileroConfig) -> VoiceActivityDetector:
    return Silero(config)


class Silero:
    def __init__(self, config: SileroConfig) -> None:
        self._threshold = config.threshold

    def listen(self) -> Callable[[bytes], bool]:
        # A model per stream: it remembers the audio before. Loading takes 0.3 ms.
        model = SileroVoiceActivityDetector()
        window = model.chunk_bytes()
        rest = b""
        speech = False

        def heard(chunk: bytes) -> bool:
            nonlocal rest, speech
            data = rest + chunk
            whole = len(data) - len(data) % window
            rest = data[whole:]
            if whole:  # else the chunk ends no window: the last verdict stands
                # Every window, not any(): the model must hear all of the audio.
                chances = [model(data[i : i + window]) for i in range(0, whole, window)]
                speech = max(chances) >= self._threshold
            return speech

        return heard
