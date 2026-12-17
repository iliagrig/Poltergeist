"""How a detector does on what it never heard: misses in other TTS models' voices, false alarms
on other speech, noise and music, through other rooms. docs/architecture/wakeword.md#evals"""

import logging
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace

import numpy as np
import torch
from livekit.wakeword_train.augment import AugConfig, GpuNoise, augment
from livekit.wakeword_train.nn import Detector

from .calibration import BATCH, alarms_per_hour, threshold_at
from .corpora import ROW, SAMPLE_RATE
from .rating import LEAD, TAIL

logger = logging.getLogger(__name__)

POSITIVE_AUG = AugConfig(p_codec=0.25, snr_db=(5.0, 25.0), p_babble=0.0)
"""A room and household noise: livekit-wakeword's training mix, without the noise that drowns
the word, so a miss is the detector's and not the mix's. Babble would be another clip's word."""


@dataclass(frozen=True)
class EvalPools:
    negatives: np.ndarray
    """(rows, ROW) int16: speech, then noise and music, a minute a row."""
    speech_rows: int
    noise: np.ndarray
    """Mixed into the rest, float16 at RMS 0.1."""
    rooms: np.ndarray
    """(n, SAMPLE_RATE) float32 impulse responses."""

    @property
    def hours(self) -> float:
        return len(self.negatives) * ROW / SAMPLE_RATE / 3600


@dataclass(frozen=True)
class Scores:
    """One detector's logits: each positive clip's peak, each confusable's, every negative frame."""

    positives: Mapping[str, np.ndarray]
    """By voice model."""
    confusables: np.ndarray
    negatives: np.ndarray
    """(rows, frames)."""


@dataclass(frozen=True)
class Result:
    misses: float
    """Share of positives below `threshold`."""
    false_alarms: float
    """An hour, at `threshold`."""
    misses_at_target: float
    """At the logit that gives one false alarm an hour on these negatives: fair between models."""
    confusables: float
    """Share of confusables that fire at `threshold`."""


def result(scores: Scores, threshold: float, voices: Sequence[str]) -> Result:
    """Misses over `voices`' positives at `threshold`, a calibrated logit."""
    peaks = np.concatenate([scores.positives[v] for v in voices])
    target = threshold_at(scores.negatives)
    return Result(
        misses=float(np.mean(peaks < threshold)),
        false_alarms=alarms_per_hour(scores.negatives, threshold),
        misses_at_target=float(np.mean(peaks < target)),
        confusables=float(np.mean(scores.confusables >= threshold))
        if len(scores.confusables)
        else 0.0,
    )


@torch.no_grad()
def score(
    dets: Mapping[str, Detector],
    positives: Mapping[str, Sequence[np.ndarray]],
    confusables: Sequence[np.ndarray],
    pools: EvalPools,
    device: str,
) -> dict[str, Scores]:
    """Every detector on the same audio, through the same rooms and noise."""
    noise = GpuNoise(pools.noise, device)
    rooms = torch.from_numpy(pools.rooms).to(device)
    nets = {name: det.to(device).eval() for name, det in dets.items()}
    peaks = {voice: _peaks(nets, clips, noise, rooms, device) for voice, clips in positives.items()}
    confused = _peaks(nets, confusables, noise, rooms, device) if confusables else {}
    frames = _negatives(nets, pools, noise, rooms, device)
    return {
        name: Scores(
            {voice: p[name] for voice, p in peaks.items()},
            confused.get(name, np.zeros(0)),
            frames[name],
        )
        for name in nets
    }


def _peaks(
    nets: Mapping[str, Detector],
    clips: Sequence[np.ndarray],
    noise: GpuNoise,
    rooms: torch.Tensor,
    device: str,
) -> dict[str, np.ndarray]:
    lead, tail = int(LEAD * SAMPLE_RATE), int(TAIL * SAMPLE_RATE)
    length = lead + max(len(c) for c in clips) + tail
    batch = np.zeros((len(clips), length), np.float32)
    for i, clip in enumerate(clips):
        batch[i, lead : lead + len(clip)] = clip
    gen = torch.Generator(device=device).manual_seed(1)
    out: dict[str, list[np.ndarray]] = {name: [] for name in nets}
    for k in range(0, len(batch), BATCH):
        x = torch.from_numpy(batch[k : k + BATCH]).to(device)
        mixed, _ = augment(x, POSITIVE_AUG, noise, rooms, babble=torch.roll(x, 1, 0), gen=gen)
        for name, det in nets.items():
            out[name].append(det(mixed).float().amax(dim=1).cpu().numpy())
    return {name: np.concatenate(parts) for name, parts in out.items()}


def _negatives(
    nets: Mapping[str, Detector],
    pools: EvalPools,
    noise: GpuNoise,
    rooms: torch.Tensor,
    device: str,
) -> dict[str, np.ndarray]:
    aug = replace(POSITIVE_AUG, snr_db=AugConfig().snr_db, p_babble=AugConfig().p_babble)
    gen = torch.Generator(device=device).manual_seed(2)
    out: dict[str, list[np.ndarray]] = {name: [] for name in nets}
    for k in range(0, len(pools.negatives), BATCH):
        x = torch.from_numpy(pools.negatives[k : k + BATCH].astype(np.float32) / 32767).to(device)
        mixed, _ = augment(x, aug, noise, rooms, babble=torch.roll(x, 1, 0), gen=gen)
        for name, det in nets.items():
            out[name].append(det(mixed).float().cpu().numpy())
        if (k // BATCH + 1) % 50 == 0:
            logger.info("eval negatives: %.0f of %.0f h", k * ROW / SAMPLE_RATE / 3600, pools.hours)
    return {name: np.concatenate(parts) for name, parts in out.items()}
