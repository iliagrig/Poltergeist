from pathlib import Path
from typing import Any

import numpy as np
import pytest
import torch
from livekit.wakeword_train import data, loop
from livekit.wakeword_train.encoders import PretrainedEncoder
from livekit.wakeword_train.nn import Detector

from felix_training_wakeword import pools, training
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
def mix() -> Pools:
    rng = np.random.default_rng(0)
    return Pools(
        speech=np.zeros((1, ROW), np.int16),
        sounds=np.zeros((1, ROW), np.int16),
        noise=rng.normal(0, 0.1, 70 * SAMPLE_RATE).astype(np.float16),
        rooms=simulate_rooms(2),
    )


def test_a_few_steps_train_on_our_noise_and_rooms(
    encoder: PretrainedEncoder,
    mix: Pools,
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

    trained = training.train(start, write(kept, "Ф+еликс", tmp_path / "set"), mix, 2, "cpu")

    after = list(trained.head.parameters())
    assert any(not torch.equal(b, a) for b, a in zip(before, after, strict=True))


def test_the_trainer_reads_the_dataset(kept: list[Clip], tmp_path: Path) -> None:
    root = write(kept, "Ф+еликс", tmp_path / "dataset")

    sets = data.load_clipsets(str(root))
    assert len(sets["positive"]) == len(kept)
    assert list(sets["positive"].ends) == [int(c.span.end * SAMPLE_RATE) for c in kept]


def test_a_rerun_reuses_the_trained_weights(
    encoder: PretrainedEncoder, kept: list[Clip], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    runs = []

    def nudged(start: Detector, *_: object) -> Detector:
        runs.append(start)
        with torch.no_grad():
            next(start.head.parameters()).add_(1.0)
        return start

    monkeypatch.setattr(training, "train", nudged)
    monkeypatch.setattr(pools, "load", lambda: None)
    first = training.fine_tuned(encoder.bake("felix"), kept, "Ф+еликс", tmp_path, 2)

    again = training.fine_tuned(encoder.bake("felix"), kept, "Ф+еликс", tmp_path, 2)
    other = training.fine_tuned(encoder.bake("feliks"), kept, "Ф+еликс", tmp_path, 2)

    assert len(runs) == 2, "the same start and clips trained once; another spelling again"
    assert torch.equal(next(again.head.parameters()), next(first.head.parameters()))
    assert other is runs[1]
