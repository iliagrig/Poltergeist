"""Silero's Russian voices saying a word: the clips a word is rated on."""

import warnings
from typing import Any, Protocol

import numpy as np
import soxr
from torch.package.package_importer import PackageImporter

from .corpora import SAMPLE_RATE
from .sources import CACHE, download, source

TEXTS = ("{word}!", "{word}, включ+и св+ет на к+ухне.")
"""The word alone and before a command. `+` stresses the vowel after it."""
SILERO_RATE = 48000


class Voices(Protocol):
    def say(self, word: str) -> list[np.ndarray]:
        """Clips of `word` at `SAMPLE_RATE`, float32. `word` may mark its stress: «Ф+еликс»."""
        ...


class Silero:
    def __init__(self) -> None:
        src = source("silero")
        path = download(src, CACHE / "silero" / "v5_cis_base.pt")
        with warnings.catch_warnings():  # its packaged code has an invalid escape in a regex
            warnings.simplefilter("ignore", SyntaxWarning)
            self._model: Any = PackageImporter(str(path)).load_pickle("tts_models", "model")
        self.speakers = [s for s in self._model.speakers if s.startswith("ru_")]

    def say(self, word: str) -> list[np.ndarray]:
        return [
            self.say_as(text.format(word=word), speaker)
            for speaker in self.speakers
            for text in TEXTS
        ]

    def say_as(self, text: str, speaker: str) -> np.ndarray:
        audio = self._model.apply_tts(text=text, speaker=speaker, sample_rate=SILERO_RATE)
        clip: np.ndarray = soxr.resample(audio.numpy(), SILERO_RATE, SAMPLE_RATE)
        return clip.astype(np.float32)
