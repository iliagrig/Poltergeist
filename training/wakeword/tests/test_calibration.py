import numpy as np

from felix_training_wakeword.calibration import Negatives, alarms_per_hour, threshold_at

HOUR_ROWS, FRAMES = 60, 750
"""An hour of minutes, 80 ms frames."""


def logits(spikes: dict[int, float], rows: int = 2 * HOUR_ROWS) -> np.ndarray:
    """Quiet audio with `spikes`: frame index → logit."""
    out = np.full(rows * FRAMES, -10.0)
    for frame, value in spikes.items():
        out[frame] = value
    return out.reshape(rows, FRAMES)


def test_two_hours_allow_two_alarms() -> None:
    assert threshold_at(logits({1000: 5.0, 30000: 4.0, 60000: 3.0})) == 3.01


def test_frames_within_two_seconds_are_one_alarm() -> None:
    burst = {1000 + i: 3.0 for i in range(10)}

    assert threshold_at(logits({**burst, 30000: 4.0})) == -9.99


def test_noise_alone_allows_none_in_less_than_an_hour() -> None:
    assert threshold_at(logits({100: 2.0}, rows=40)) == 2.01


def test_alarms_an_hour_count_a_burst_once() -> None:
    burst = {1000 + i: 3.0 for i in range(10)}

    assert alarms_per_hour(logits({**burst, 30000: 4.0}), threshold=3.0) == 1.0


def test_sounds_are_calibrated_with_noise_not_speech(negs: Negatives) -> None:
    assert negs.speech_rows == 2
    assert len(negs.audio) == 2 + 1 + 1, "speech, sounds, noise alone"
