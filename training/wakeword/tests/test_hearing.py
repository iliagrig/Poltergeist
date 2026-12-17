# ruff: noqa: RUF003 - Russian words
import numpy as np
import pytest

from felix_training_wakeword.corpora import SAMPLE_RATE
from felix_training_wakeword.hearing import GAP, Word, find, hear, utterance, word_end

WAKE = {"феликс", "feliks", "felix"}


def sound(*spans: tuple[float, float], length: float = 2.0) -> np.ndarray:
    """Silence with a hum over each (start, end) second."""
    audio = np.zeros(int(length * SAMPLE_RATE), np.float32)
    for start, end in spans:
        audio[int(start * SAMPLE_RATE) : int(end * SAMPLE_RATE)] = 0.3
    return audio


def test_a_word_ends_where_its_sound_does() -> None:
    feliks = sound((0.2, 0.7), (0.78, 0.95))  # «Фелик», the stop before «с», «с»

    assert word_end(feliks, 0.2, 0.6, after=None) == pytest.approx(0.95)


def test_a_word_doesnt_run_into_the_next() -> None:
    run_on = sound((0.2, 1.5))

    assert word_end(run_on, 0.2, 0.6, after=0.7) == pytest.approx(0.7)


def test_an_end_in_a_pause_moves_back_to_the_sound() -> None:
    paused = sound((0.2, 0.8), (1.5, 1.9))

    assert word_end(paused, 0.2, 1.2, after=1.5) == pytest.approx(0.8)


def test_a_positive_is_found_by_any_spelling_of_the_word() -> None:
    words = [Word("Felix,", 0.2, 0.6), Word("который", 0.7, 1.0), Word("час?", 1.0, 1.3)]

    span = find(words, sound((0.2, 1.3)), "Феликс", WAKE)

    assert span is not None
    assert span.start == 0.2
    assert span.end == pytest.approx(0.7)


def test_a_positive_whisper_didnt_hear_is_dropped() -> None:
    assert find([Word("Феникс", 0.2, 0.6)], sound((0.2, 0.6)), "Феликс", WAKE) is None


def test_a_confusable_heard_as_the_word_is_dropped() -> None:
    assert find([Word("Феликс!", 0.2, 0.6)], sound((0.2, 0.6)), "Феникс", WAKE) is None


def test_a_confusable_may_be_one_letter_off() -> None:
    assert find([Word("Филип", 0.2, 0.6)], sound((0.2, 0.6)), "Филипп", WAKE) is not None
    assert find([Word("Филиппа", 0.2, 0.6)], sound((0.2, 0.6)), "Филипп", WAKE) is not None
    assert find([Word("Филин", 0.2, 0.6)], sound((0.2, 0.6)), "Филипп", WAKE) is None
    assert find([Word("Рекс", 0.2, 0.6)], sound((0.2, 0.6)), "Макс", WAKE) is None


def test_a_command_alone_spans_the_utterance() -> None:
    audio = sound((0.3, 1.1))

    assert find([Word("стоп", 0.3, 1.1)], audio, "", WAKE) == utterance(audio)
    assert find([], audio, "", WAKE) is None


def test_packed_clips_get_their_own_words() -> None:
    clips = [sound((0.1, 0.5), length=1.0), sound((0.2, 0.9), length=1.5)]
    second = 1.0 + GAP

    def transcribe(audio: np.ndarray) -> list[Word]:
        assert len(audio) == int((2.5 + 2 * GAP) * SAMPLE_RATE)
        return [Word("один", 0.1, 0.5), Word("два", second + 0.2, second + 0.9)]

    heard = hear(clips, transcribe)

    assert [[w.text for w in words] for words in heard] == [["один"], ["два"]]
    assert heard[1][0].start == pytest.approx(0.2)
