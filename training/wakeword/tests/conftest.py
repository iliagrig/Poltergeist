from collections.abc import Sequence
from pathlib import Path

import numpy as np
import pytest
import soundfile as sf
import torch
from livekit.wakeword_train import data
from livekit.wakeword_train.augment import AugConfig
from livekit.wakeword_train.encoders import PretrainedEncoder
from livekit.wakeword_train.nn import Detector, Encoder, Head

from felix_training_wakeword import clips
from felix_training_wakeword.calibration import Negatives, negatives
from felix_training_wakeword.clips import Job, Order
from felix_training_wakeword.corpora import ROW, SAMPLE_RATE
from felix_training_wakeword.hearing import Word, _speech
from felix_training_wakeword.pools import Pools, simulate_rooms
from felix_training_wakeword.voices import Voices


class Tones:
    """Voices that hum: clips shaped like speech, half a second in."""

    def say(self, word: str) -> list[np.ndarray]:  # noqa: ARG002 - hums any word
        t = np.arange(SAMPLE_RATE) / SAMPLE_RATE
        return [
            np.concatenate([np.zeros(SAMPLE_RATE // 2), 0.3 * np.sin(2 * np.pi * f * t)]).astype(
                np.float32
            )
            for f in (220.0, 330.0, 440.0, 550.0)
        ]


@pytest.fixture(scope="session")
def encoder() -> PretrainedEncoder:
    """livekit-wakeword's architecture, tiny and untrained: the real one is a 37 MB download."""
    torch.manual_seed(0)
    encoder = Encoder(dim=16, d=32, layers=2, heads=2, sub_c=8)
    head = Head(16, layer_dim=16, n_blocks=1, n_heads=2)
    return PretrainedEncoder(Detector(encoder, head), top=1).eval()


@pytest.fixture(scope="session")
def negs() -> Negatives:
    rng = np.random.default_rng(0)
    pools = Pools(
        speech=rng.normal(0, 3000, (2, ROW)).astype(np.int16),
        sounds=rng.normal(0, 3000, (1, ROW)).astype(np.int16),
        noise=rng.normal(0, 0.1, 70 * SAMPLE_RATE).astype(np.float16),
        rooms=simulate_rooms(2),
    )
    return negatives(pools, AugConfig(), "cpu", noise_rows=1)


@pytest.fixture
def voices() -> Voices:
    return Tones()


class Hum:
    """A TTS that hums each line for a second, from 0.2 s to 0.8 s."""

    name = "hum"

    def __init__(self) -> None:
        self.said: list[str] = []

    def say(self, jobs: Sequence[Job], out: Path) -> None:
        out.mkdir(parents=True, exist_ok=True)
        for job in jobs:
            if not (out / f"{job.id}.wav").exists():
                audio = np.zeros(SAMPLE_RATE, np.float32)
                audio[int(0.2 * SAMPLE_RATE) : int(0.8 * SAMPLE_RATE)] = 0.3
                sf.write(out / f"{job.id}.wav", audio, SAMPLE_RATE)
                self.said.append(job.text)


class Hears:
    """Whisper that hears «Феликс» in every hum."""

    def __init__(self) -> None:
        self.calls = 0

    def __call__(self, audio: np.ndarray) -> list[Word]:
        self.calls += 1
        return [Word("Феликс", start, end) for start, end in _speech(audio)]


@pytest.fixture
def hum() -> Hum:
    return Hum()


@pytest.fixture
def hears() -> Hears:
    return Hears()


@pytest.fixture
def order(hum: Hum) -> Order:
    """A few lines of each kind, hummed."""
    return Order(hum, ["a calm voice", "a husky voice"], positives=6, confusables=4, speech=2)


@pytest.fixture
def cache(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Clips and livekit-wakeword's clip sets in a folder of their own."""
    monkeypatch.setattr(clips, "CACHE", tmp_path)
    monkeypatch.setattr(data, "CACHE", tmp_path / "livekit")
    return tmp_path


@pytest.fixture
def kept(cache: Path, order: Order, hears: Hears) -> list[clips.Clip]:  # noqa: ARG001 - in its folder
    """The hummed clips Whisper heard: the positives."""
    return clips.make("Ф+еликс", ("Феникс",), [order], lambda: hears, "felix")
