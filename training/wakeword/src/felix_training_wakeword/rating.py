"""How well a word's baked detector catches it: the share of synthetic wakes it hears."""

import logging
import math
import time
from dataclasses import dataclass

import numpy as np
import torch
from livekit.wakeword_train.encoders import PretrainedEncoder
from livekit.wakeword_train.nn import FRAME, N_CTX, Detector

from .calibration import Calibration, Negatives, calibrate
from .corpora import SAMPLE_RATE

LEAD = 2.0
"""Seconds of silence before a clip: the detector hears a whole window, as on a node."""
TAIL = 1.0
PRE_ROLL_MARGIN = 0.3
"""Seconds before the word's start that a node sends: docs/architecture/wakeword.md."""
TEMPERATURE = 2.0
"""Spreads the calibrated scores: livekit-wakeword's default."""
GOOD, FAIR = 0.9, 0.7

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class Rating:
    word: str
    baked: str
    """The spelling the detector was baked for."""
    caught: float
    """Share of the clips whose score reaches 0.5: about one false alarm an hour."""
    calibration: Calibration
    peaks: np.ndarray
    """Each clip's highest logit."""
    pre_roll: float

    @property
    def verdict(self) -> str:
        if self.caught >= GOOD:
            return "good"
        if self.caught >= FAIR:
            return "works; the hub's check carries more"
        return "poor, pick another word"

    def score(self, logit: float) -> float:
        """A logit as the exported model scores it: 0.5 at the threshold."""
        return 1 / (1 + math.exp(-(logit - self.calibration.threshold) / TEMPERATURE))

    @property
    def sure(self) -> float | None:
        """The score no negative reached, if some clips reach it."""
        top = self.calibration.top_negative
        if not (self.peaks > top).any():
            return None
        return math.ceil(self.score(top) * 100) / 100


@dataclass(frozen=True)
class _Heard:
    peaks: np.ndarray
    lags: np.ndarray
    """Seconds from each clip's start of speech to its first frame at the threshold."""


def rate(
    encoder: PretrainedEncoder,
    word: str,
    spellings: list[str],
    clips: list[np.ndarray],
    negs: Negatives,
) -> Rating:
    """The best of `spellings` for `word`: most clips caught, then the widest margin."""
    best: Rating | None = None
    for spelling in spellings:
        started = time.monotonic()
        rating = rate_detector(encoder.bake(spelling), word, spelling, clips, negs)
        took = time.monotonic() - started
        logger.info("  %s: catches %.0f%%, %.0f s", spelling, rating.caught * 100, took)
        if best is None or _rank(rating) > _rank(best):
            best = rating
    if best is None:
        raise ValueError("no spellings to try")
    return best


def rate_detector(
    det: Detector, word: str, spelling: str, clips: list[np.ndarray], negs: Negatives
) -> Rating:
    """`det`, baked for `spelling` and maybe trained, on `clips` of `word`."""
    calibration = calibrate(det, negs)
    heard = _hear(det, clips, calibration.threshold, negs.audio.device)
    caught = heard.lags[np.isfinite(heard.lags)]
    lag = float(np.percentile(caught, 95)) if len(caught) else 0.0
    return Rating(
        word=word,
        baked=spelling,
        caught=float(np.mean(heard.peaks >= calibration.threshold)),
        calibration=calibration,
        peaks=heard.peaks,
        pre_roll=round(lag + PRE_ROLL_MARGIN, 2),
    )


def _rank(r: Rating) -> tuple[float, float]:
    return r.caught, float(np.median(r.peaks)) - r.calibration.threshold


@torch.no_grad()
def _hear(
    det: torch.nn.Module, clips: list[np.ndarray], threshold: float, device: torch.device
) -> _Heard:
    lead, tail = int(LEAD * SAMPLE_RATE), int(TAIL * SAMPLE_RATE)
    length = lead + max(len(c) for c in clips) + tail
    batch = np.zeros((len(clips), length), np.float32)
    for i, clip in enumerate(clips):
        batch[i, lead : lead + len(clip)] = clip
    det = det.to(device).eval()
    logits = np.concatenate(
        [
            det(torch.from_numpy(batch[k : k + 8]).to(device)).float().cpu().numpy()
            for k in range(0, len(batch), 8)
        ]
    )
    ends = (np.arange(logits.shape[1]) + N_CTX) * FRAME / SAMPLE_RATE - LEAD
    lags = np.full(len(clips), np.inf)
    for i, (row, clip) in enumerate(zip(logits, clips, strict=True)):
        firing = np.flatnonzero(row >= threshold)
        if len(firing):
            lags[i] = ends[firing[0]] - speech_start(clip)
    return _Heard(logits.max(axis=1), lags)


def speech_start(clip: np.ndarray, frame: int = SAMPLE_RATE // 100) -> float:
    """Seconds to the first 10 ms frame within 30 dB of the loudest: TTS clips have no noise."""
    frames = clip[: len(clip) // frame * frame].reshape(-1, frame)
    rms = np.sqrt(np.mean(frames**2, axis=1))
    return float(np.argmax(rms >= rms.max() * 10 ** (-30 / 20))) * frame / SAMPLE_RATE
