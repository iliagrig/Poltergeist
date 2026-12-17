"""Fine-tuning a baked detector on its clips: livekit-wakeword's trainer, our noise and rooms."""

import hashlib
import logging
from collections.abc import Sequence
from dataclasses import dataclass, replace
from pathlib import Path
from unittest.mock import patch

import numpy as np
import torch
from livekit.wakeword_train import data, loop
from livekit.wakeword_train.encoders import PretrainedEncoder
from livekit.wakeword_train.nn import Detector

from . import evaldata, pools
from .calibration import Negatives
from .clips import Clip
from .dataset import write
from .evals import Result, result, score
from .pools import Pools
from .rating import Rating, rate_detector
from .sources import source

logger = logging.getLogger(__name__)

STEPS = 5000
"""livekit-wakeword's default: 256 windows of 2.56 s a step."""
P_PARTY = 0.3
"""Windows with overlapping talkers: livekit-wakeword's for the standard tier."""
BACKGROUND = ("librispeech", "fleurs", "common_voice")
"""The speech livekit-wakeword's trainer streams between the clips."""
DIAGNOSTIC = "qwen3_tts"
"""Eval voices from training's own model: they show what training learned of Qwen3-TTS."""
MOST_FALSE_ALARMS = 2.0
"""An hour, on the eval negatives: docs/architecture/wakeword.md#evals."""


def train(start: Detector, dataset: Path, mix: Pools, steps: int, device: str) -> Detector:
    """`start` fine-tuned: the encoder's top 2 blocks and the head, livekit-wakeword's default.

    livekit-wakeword's own noise and rooms have unclear licenses: ours take their place.
    """
    for name in BACKGROUND:
        source(name)
    config = loop.TrainConfig(steps=steps, aug=replace(loop.default_aug(start), p_party=P_PARTY))
    with (
        patch.object(data, "noise_pool", lambda: mix.noise),
        patch.object(data, "rir_pool", lambda: mix.rooms),
    ):
        return loop.train(
            start, [str(dataset)], config, device=device, log_every=max(1, min(500, steps // 10))
        )


@dataclass(frozen=True)
class Outcome:
    trained: Detector
    rating: Rating
    """The trained detector on Silero's clips: its calibration, `sure` and `pre_roll`."""
    evals: dict[str, Result]
    """`baked` and `trained` on the eval voices."""
    diagnostic: dict[str, Result]
    """The same on Qwen3-TTS voices training didn't hear."""

    @property
    def ships(self) -> bool:
        """Fewer misses at the same false alarms, and false alarms within the target."""
        baked, trained = self.evals["baked"], self.evals["trained"]
        return (
            trained.misses_at_target < baked.misses_at_target
            and trained.false_alarms <= MOST_FALSE_ALARMS
        )


@dataclass(frozen=True)
class Baked:
    """The word as baked, and what rated it: Silero's clips and the calibration negatives."""

    encoder: PretrainedEncoder
    rating: Rating
    clips: Sequence[np.ndarray]
    negatives: Negatives


def fine_tuned(
    start: Detector, clips: Sequence[Clip], word: str, folder: Path, steps: int
) -> Detector:
    """`start` trained on `clips`, once: a rerun that changes calibration or evals reuses it."""
    key = hashlib.sha256(f"{steps}|{P_PARTY}".encode())
    for param in start.state_dict().values():  # the spelling it was baked for
        key.update(param.detach().cpu().numpy().tobytes())
    for clip in sorted(f"{c.model}-{c.job.id}" for c in clips):
        key.update(clip.encode())
    saved = folder / f"trained-{key.hexdigest()[:12]}.pt"
    if saved.exists():
        logger.info("training: done before, %s", saved.name)
        start.load_state_dict(torch.load(saved, map_location="cpu"))
        return start
    device = loop.default_device()
    logger.info("training: %d steps on %s", steps, device)
    trained = train(start, write(clips, word, folder / "dataset"), pools.load(), steps, device)
    torch.save(trained.state_dict(), saved)
    return trained


def train_word(
    start: Baked, clips: tuple[Sequence[Clip], Sequence[Clip]], folder: Path, steps: int
) -> Outcome:
    """The baked detector trained on the training clips, and both judged on the eval clips.

    The trained one is calibrated and rated as the baked one was.
    """
    train_clips, eval_clips = clips
    encoder, baked = start.encoder, start.rating
    device = loop.default_device()
    trained = fine_tuned(encoder.bake(baked.baked), train_clips, baked.word, folder, steps)
    rating = rate_detector(trained, baked.word, baked.baked, list(start.clips), start.negatives)
    positives: dict[str, list[np.ndarray]] = {}
    for clip in eval_clips:
        if clip.job.kind == "positive":
            positives.setdefault(clip.model, []).append(clip.audio)
    confusables = [c.audio for c in eval_clips if c.job.kind == "confusable"]
    dets = {"baked": encoder.bake(baked.baked), "trained": trained}
    scores = score(dets, positives, confusables, evaldata.load(), device)
    threshold = {"baked": baked.calibration.threshold, "trained": rating.calibration.threshold}
    voices = [v for v in positives if v != DIAGNOSTIC]
    held_out = [v for v in positives if v == DIAGNOSTIC]
    return Outcome(
        trained,
        rating,
        {name: result(scores[name], threshold[name], voices) for name in dets},
        {name: result(scores[name], threshold[name], held_out) for name in dets if held_out},
    )
