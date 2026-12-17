"""Clips in livekit-wakeword-bench's format: what livekit-wakeword's trainer reads."""

import shutil
from collections.abc import Sequence
from pathlib import Path

from livekit_wakeword_bench.dataset import ShardWriter

from .clips import Clip
from .corpora import SAMPLE_RATE
from .hearing import utterance
from .spelling import bare

CATEGORY = {"positive": "positive", "confusable": "adversarial", "speech": "speech"}


def write(clips: Sequence[Clip], word: str, root: Path) -> Path:
    """`root/data/train-*.parquet`, rebuilt from the clips."""
    shutil.rmtree(root, ignore_errors=True)
    writer = ShardWriter(root, "train", SAMPLE_RATE)
    for clip in clips:
        whole = utterance(clip.audio)
        positive = clip.job.kind == "positive"
        # the trainer places a confusable by its utterance's end: give it the confusable's own,
        # so it ends where a wake would
        on, off = (whole.start, whole.end) if positive else (clip.span.start, clip.span.end)
        writer.add(
            clip.audio,
            {
                "id": f"{clip.model}-{clip.job.id}",
                "label": int(positive),
                "category": CATEGORY[clip.job.kind],
                "wake_word": bare(word),
                "text": clip.job.text,
                "phrase": clip.job.phrase,
                "provider": clip.model,
                "voice_id": clip.job.voice,
                "onset_s": on,
                "offset_s": off,
                "phrase_onset_s": clip.span.start,
                "phrase_offset_s": clip.span.end,
            },
        )
    writer.flush()
    return root
