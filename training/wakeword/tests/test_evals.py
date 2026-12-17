import numpy as np
from livekit.wakeword_train.encoders import PretrainedEncoder

from felix_training_wakeword.corpora import ROW, SAMPLE_RATE
from felix_training_wakeword.evaldata import EVAL_CACHE
from felix_training_wakeword.evals import EvalPools, Scores, result, score
from felix_training_wakeword.pools import simulate_rooms


def eval_pools() -> EvalPools:
    rng = np.random.default_rng(0)
    return EvalPools(
        negatives=rng.normal(0, 3000, (2, ROW)).astype(np.int16),
        speech_rows=1,
        noise=rng.normal(0, 0.1, 70 * SAMPLE_RATE).astype(np.float16),
        rooms=simulate_rooms(2),
    )


def test_every_detector_hears_the_same_audio(encoder: PretrainedEncoder) -> None:
    clip = (0.3 * np.sin(np.arange(SAMPLE_RATE) / 10)).astype(np.float32)
    det = encoder.bake("felix")

    scores = score({"a": det, "b": det}, {"voxcpm2": [clip, clip]}, [clip], eval_pools(), "cpu")

    a, b = scores["a"], scores["b"]
    assert np.array_equal(a.positives["voxcpm2"], b.positives["voxcpm2"])
    assert np.array_equal(a.negatives, b.negatives)
    assert a.negatives.shape[0] == 2
    assert len(a.confusables) == 1


def test_misses_count_positives_below_the_threshold() -> None:
    quiet = np.full((60, 750), -10.0)
    scores = Scores(
        {"voxcpm2": np.array([1.0, 3.0]), "qwen3_tts": np.array([0.0])}, np.array([2.5]), quiet
    )

    r = result(scores, 2.0, ["voxcpm2"])

    assert r.misses == 0.5
    assert r.false_alarms == 0
    assert r.misses_at_target == 0.0, "nothing negative fires, so the bar drops"
    assert r.confusables == 1.0


def test_eval_data_lives_where_the_doc_says() -> None:
    assert EVAL_CACHE.parts[-3:] == ("felix", "evals", "wakeword")
