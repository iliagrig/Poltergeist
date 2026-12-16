import numpy as np
import pytest
import torch
from livekit.wakeword_train.augment import AugConfig
from livekit.wakeword_train.encoders import PretrainedEncoder
from livekit.wakeword_train.nn import Detector, Encoder, Head

from felix_training_wakeword.calibration import Negatives, negatives
from felix_training_wakeword.pools import ROW, SAMPLE_RATE, Pools, simulate_rooms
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
        noise=rng.normal(0, 0.1, 70 * SAMPLE_RATE).astype(np.float16),
        rooms=simulate_rooms(2),
    )
    return negatives(pools, AugConfig(), "cpu", noise_rows=1)


@pytest.fixture
def voices() -> Voices:
    return Tones()
