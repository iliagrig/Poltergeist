from pathlib import Path
from typing import Any

import numpy as np
import pytest
import torch
from livekit.wakeword_train import data, loop
from livekit.wakeword_train.encoders import PretrainedEncoder

from felix_training_wakeword import training
from felix_training_wakeword.clips import Clip
from felix_training_wakeword.corpora import ROW, SAMPLE_RATE
from felix_training_wakeword.dataset import write
from felix_training_wakeword.pools import Pools, simulate_rooms


class Babble:
    """Background speech without the network."""

    def __init__(self, *_: Any, **__: Any) -> None:
        pass

    def crop(self, rng: np.random.Generator, length: int) -> np.ndarray:
        return rng.normal(0, 1000, length).astype(np.int16)


def in_process(*args: Any, **kwargs: Any) -> torch.utils.data.DataLoader[Any]:
    """The trainer's loader without worker processes, so these patches reach the data."""
    kwargs.update(num_workers=0, prefetch_factor=None, persistent_workers=False, timeout=0)
    return torch.utils.data.DataLoader(*args, **kwargs)


@pytest.fixture
def pools() -> Pools:
    rng = np.random.default_rng(0)
    return Pools(
        speech=np.zeros((1, ROW), np.int16),
        sounds=np.zeros((1, ROW), np.int16),
        noise=rng.normal(0, 0.1, 70 * SAMPLE_RATE).astype(np.float16),
        rooms=simulate_rooms(2),
    )


def test_a_few_steps_train_on_our_noise_and_rooms(
    encoder: PretrainedEncoder,
    pools: Pools,
    kept: list[Clip],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(data, "negative_speech_files", lambda: [("speech", "file")])
    monkeypatch.setattr(data, "StreamPool", Babble)
    monkeypatch.setattr(loop, "DataLoader", in_process)
    monkeypatch.setattr(data, "noise_pool", lambda: pytest.fail("used livekit-wakeword's noise"))
    start = encoder.bake("felix")
    before = [p.detach().clone() for p in start.head.parameters()]

    trained = training.train(start, write(kept, "Ф+еликс", tmp_path / "set"), pools, 2, "cpu")

    after = list(trained.head.parameters())
    assert any(not torch.equal(b, a) for b, a in zip(before, after, strict=True))


def test_the_trainer_reads_the_dataset(kept: list[Clip], tmp_path: Path) -> None:
    root = write(kept, "Ф+еликс", tmp_path / "dataset")

    sets = data.load_clipsets(str(root))
    assert len(sets["positive"]) == len(kept)
    assert list(sets["positive"].ends) == [int(c.span.end * SAMPLE_RATE) for c in kept]
