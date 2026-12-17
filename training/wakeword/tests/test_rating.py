import numpy as np
from livekit.wakeword_train.encoders import PretrainedEncoder

from felix_training_wakeword.calibration import Negatives
from felix_training_wakeword.corpora import SAMPLE_RATE
from felix_training_wakeword.rating import PRE_ROLL_MARGIN, rate, speech_start
from felix_training_wakeword.voices import Voices


def test_rates_every_spelling_and_keeps_the_best(
    encoder: PretrainedEncoder, negs: Negatives, voices: Voices
) -> None:
    clips = voices.say("Ф+еликс")

    rating = rate(encoder, "Ф+еликс", ["феликс", "feliks", "felix"], clips, negs)

    assert rating.baked in {"феликс", "feliks", "felix"}
    assert 0 <= rating.caught <= 1
    assert len(rating.peaks) == len(clips)
    assert rating.pre_roll >= PRE_ROLL_MARGIN


def test_the_threshold_scores_one_half(
    encoder: PretrainedEncoder, negs: Negatives, voices: Voices
) -> None:
    rating = rate(encoder, "Ф+еликс", ["felix"], voices.say("Ф+еликс"), negs)

    assert rating.score(rating.calibration.threshold) == 0.5
    assert rating.sure is None or 0.5 <= rating.sure <= 1


def test_speech_starts_where_the_clip_gets_loud() -> None:
    clip = np.concatenate([np.zeros(SAMPLE_RATE // 2), np.full(SAMPLE_RATE, 0.3)])

    assert speech_start(clip.astype(np.float32)) == 0.5
