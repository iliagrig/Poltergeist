"""Where a detector's logit crosses one false alarm an hour.

livekit-wakeword's `calibration_logit`, on our pools: its own downloads noise and rooms whose
licenses we can't use (docs/architecture/wakeword.md#data).
"""

from dataclasses import dataclass

import numpy as np
import torch
from livekit.wakeword_train.augment import AugConfig, GpuNoise, augment
from livekit.wakeword_train.nn import FRAME, Detector

from .corpora import ROW, SAMPLE_RATE
from .pools import Pools

FALSE_ALARMS = 1.0
"""An hour: what `threshold` allows on the negatives."""
DEBOUNCE = 2.0
"""Seconds: frames firing within it count as one alarm."""
NOISE_ROWS = 40
"""Minutes of noise alone, beside the speech and sounds."""
BATCH = 8


@dataclass(frozen=True)
class Negatives:
    """Calibration audio after rooms, noise and codecs, made once for every word."""

    audio: torch.Tensor
    """(rows, ROW) float16 on the detector's device."""
    speech_rows: int


@dataclass(frozen=True)
class Calibration:
    threshold: float
    """The logit that fires about `FALSE_ALARMS` an hour on speech, and no more on sounds and
    noise."""
    top_negative: float
    """The highest logit any negative frame reached."""


@torch.no_grad()
def negatives(pools: Pools, aug: AugConfig, device: str, noise_rows: int = NOISE_ROWS) -> Negatives:
    rows = np.concatenate([pools.speech, pools.sounds, np.zeros((noise_rows, ROW), np.int16)])
    played = len(pools.speech) + len(pools.sounds)
    noise = GpuNoise(pools.noise, device)
    rooms = torch.from_numpy(pools.rooms).to(device)
    gen = torch.Generator(device=device).manual_seed(0)
    out = []
    for k in range(0, len(rows), BATCH):
        x = torch.from_numpy(rows[k : k + BATCH].astype(np.float32) / 32767).to(device)
        noise_only = torch.arange(k, k + len(x), device=device) >= played
        babble = torch.roll(x, 1, 0)
        mixed, _ = augment(x, aug, noise, rooms, babble=babble, gen=gen, noise_only=noise_only)
        out.append(mixed.half())
    return Negatives(torch.cat(out), len(pools.speech))


@torch.no_grad()
def calibrate(det: Detector, negs: Negatives) -> Calibration:
    det = det.to(negs.audio.device).eval()
    logits = np.concatenate(
        [
            det(negs.audio[k : k + BATCH].float()).float().cpu().numpy()
            for k in range(0, len(negs.audio), BATCH)
        ]
    )
    speech, rest = logits[: negs.speech_rows], logits[negs.speech_rows :]
    threshold = threshold_at(speech)
    if len(rest):
        threshold = max(threshold, threshold_at(rest))
    return Calibration(threshold, float(logits.max()))


def threshold_at(logits: np.ndarray) -> float:
    """The lowest logit whose debounced alarms stay within `FALSE_ALARMS` an hour.

    `logits`: (rows, frames), each row a minute of audio after the one before.
    """
    hours, at = _times(logits)
    flat, at = logits.ravel(), at.ravel()
    order = np.argsort(-flat, kind="stable")
    for value in np.unique(np.round(flat, 2))[::-1]:
        firing = np.sort(at[order[: np.searchsorted(-flat[order], -value, side="right")]])
        if _alarms(firing) / hours > FALSE_ALARMS:
            return float(value) + 0.01
    return float(flat.min())


def alarms_per_hour(logits: np.ndarray, threshold: float) -> float:
    """Debounced alarms an hour at `threshold`, on rows as `threshold_at` takes them."""
    hours, at = _times(logits)
    return _alarms(np.sort(at[logits >= threshold])) / hours


def _times(logits: np.ndarray) -> tuple[float, np.ndarray]:
    """Hours of audio, and each frame's time in seconds."""
    rows, frames = logits.shape
    times = (np.arange(rows)[:, None] * ROW + np.arange(frames)[None] * FRAME) / SAMPLE_RATE
    return rows * ROW / SAMPLE_RATE / 3600, times


def _alarms(times: np.ndarray) -> int:
    count, last = 0, -np.inf
    for t in times:
        if t - last >= DEBOUNCE:
            count, last = count + 1, t
    return count
