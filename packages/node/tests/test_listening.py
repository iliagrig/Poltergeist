import asyncio
from collections.abc import AsyncIterable, AsyncIterator, Callable

import pytest

from felix_node.application.listening import WAIT, DetectionError, Listener
from felix_protocol import LONGEST_PHRASE, SAMPLE_RATE
from felix_sdk import VoiceActivityDetector

SPEECH = b"\x7f\x00" * (SAMPLE_RATE // 10)
"""0.1 s, loud."""
HUSH = b"\x01\x00" * (SAMPLE_RATE // 10)
"""0.1 s, quiet: no speech, but a mic that works."""


class Loudness:
    """Hears speech in loud chunks."""

    def __init__(self, fails: Exception | None = None) -> None:
        self.fails = fails

    def listen(self) -> Callable[[bytes], bool]:
        def speech(chunk: bytes) -> bool:
            if self.fails:
                raise self.fails
            return max(chunk, default=0) >= 0x40

        return speech


def listener(vad: VoiceActivityDetector | None = None) -> Listener:
    return Listener(vad, pause=0.5)


async def chunks(*recorded: bytes) -> AsyncIterator[bytes]:
    for chunk in recorded:
        yield chunk


def collected(audio: AsyncIterable[bytes]) -> list[bytes]:
    async def collect() -> list[bytes]:
        return [chunk async for chunk in audio]

    return asyncio.run(collect())


@pytest.mark.parametrize(
    ("recorded", "sent"),
    [
        ([SPEECH, *[HUSH] * 8], [SPEECH, *[HUSH] * 5]),
        ([SPEECH, *[HUSH] * 4, SPEECH, *[HUSH] * 8], [SPEECH, *[HUSH] * 4, SPEECH, *[HUSH] * 5]),
        ([HUSH] * 80, [HUSH] * round(WAIT * 10)),
        ([SPEECH] * 200, [SPEECH] * round(LONGEST_PHRASE * 10)),
        ([HUSH, SPEECH], [HUSH, SPEECH]),
    ],
    ids=["a pause", "a shorter pause goes on", "nothing said", "the longest", "the audio ends"],
)
def test_a_phrase_ends_on(recorded: list[bytes], sent: list[bytes]) -> None:
    phrase = listener(Loudness()).phrase(chunks(*recorded))
    assert collected(phrase) == sent
    assert phrase.ended.is_set()


def test_without_a_voice_activity_detector_the_phrase_lasts_as_long_as_its_recording() -> None:
    assert not listener().ends_on_pause
    assert len(collected(listener().phrase(chunks(SPEECH, *[HUSH] * 80)))) == 81


def test_a_failing_voice_activity_detector_is_named() -> None:
    phrase = listener(Loudness(fails=RuntimeError("no model"))).phrase(chunks(SPEECH))
    with pytest.raises(DetectionError, match=r"^voice activity detection failed: no model$"):
        collected(phrase)


@pytest.mark.parametrize(
    ("recorded", "silent"),
    [([bytes(3200), bytes(3200)], True), ([bytes(3200), HUSH], False), ([], False)],
    ids=["only zeros", "a quiet room", "no audio"],
)
def test_only_zeros_mean_a_blocked_microphone(recorded: list[bytes], silent: bool) -> None:
    phrase = listener().phrase(chunks(*recorded))
    collected(phrase)
    assert phrase.silent == silent


def test_audio_heard_before_goes_first_and_the_pause_counts_after_it() -> None:
    before = [SPEECH, HUSH, HUSH]
    phrase = listener(Loudness()).phrase(chunks(*[HUSH] * 3, SPEECH, *[HUSH] * 8), before=before)
    assert collected(phrase) == [*before, *[HUSH] * 3, SPEECH, *[HUSH] * 5]


def test_audio_heard_before_counts_towards_the_longest() -> None:
    before = [SPEECH] * 10
    sent = collected(listener(Loudness()).phrase(chunks(*[SPEECH] * 200), before=before))
    assert len(sent) == round(LONGEST_PHRASE * 10)


def heard(listener: Listener, *recorded: bytes, within: float = 0.5) -> tuple[bytes, ...] | None:
    return asyncio.run(listener.speech(chunks(*recorded), within=within))


def test_speech_that_starts_in_time_comes_with_the_audio_just_before_it() -> None:
    quiet = [bytes([n, 0]) * (SAMPLE_RATE // 10) for n in range(1, 5)]
    assert heard(listener(Loudness()), *quiet, SPEECH, HUSH) == (b"".join(quiet[1:]), SPEECH)
    assert heard(listener(Loudness()), SPEECH) == (SPEECH,)


@pytest.mark.parametrize(
    ("vad", "recorded"),
    [(Loudness(), [*[HUSH] * 5, SPEECH]), (Loudness(), [HUSH]), (None, [SPEECH])],
    ids=["too late", "the audio ends", "no detector"],
)
def test_no_speech_in_time_is_none(vad: Loudness | None, recorded: list[bytes]) -> None:
    assert heard(listener(vad), *recorded) is None


def test_once_speech_has_started_the_pause_may_come_at_once() -> None:
    phrase = listener(Loudness()).phrase(chunks(*[HUSH] * 8), before=[SPEECH], speaking=True)
    assert collected(phrase) == [SPEECH, *[HUSH] * 5]
