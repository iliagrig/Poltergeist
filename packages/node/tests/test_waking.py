import asyncio
from collections.abc import AsyncIterator, Callable

import pytest

from felix_node.application.waking import WakeError, Waker, Woken
from felix_protocol import SAMPLE_RATE, Wake
from felix_sdk import WakeWord, Woke

HUSH = b"\x01\x00" * (SAMPLE_RATE // 10)
"""0.1 s, quiet."""
LOUD = b"\x02\x00" * (SAMPLE_RATE // 10)
KNOCK = b"\x55\x00" * (SAMPLE_RATE // 10)
"""0.1 s that completes the word."""


class Knocks:
    """Wakes on a knock, unsure."""

    def __init__(self, pre_roll: float = 0.15, fails: Exception | None = None) -> None:
        self.word = WakeWord(spellings=("knock", "нок"), pre_roll=pre_roll)
        self.fails = fails
        self.streams = 0

    def listen(self) -> Callable[[bytes], Woke | None]:
        self.streams += 1

        def heard(chunk: bytes) -> Woke | None:
            if self.fails:
                raise self.fails
            return Woke(0.6, sure=False) if 0x55 in chunk else None

        return heard


async def chunks(*recorded: bytes) -> AsyncIterator[bytes]:
    for chunk in recorded:
        yield chunk


def woken(detector: Knocks, *recorded: bytes) -> Woken:
    return asyncio.run(Waker(detector).wait(chunks(*recorded)))


def test_the_word_wakes_it_with_the_audio_from_pre_roll_before() -> None:
    got = woken(Knocks(pre_roll=0.15), HUSH, LOUD, KNOCK, HUSH)
    assert got.wake == Wake(score=0.6, sure=False, spellings=("knock", "нок"))
    assert got.before == (LOUD[-len(LOUD) // 2 :], KNOCK)


def test_pre_roll_takes_what_there_is() -> None:
    assert woken(Knocks(pre_roll=1.0), LOUD, KNOCK).before == (LOUD, KNOCK)


def test_the_word_is_shown_as_the_user_reads_it() -> None:
    assert Waker(Knocks()).word == "Knock"


def test_each_wait_starts_afresh() -> None:
    detector = Knocks()
    waker = Waker(detector)

    async def twice() -> None:
        await waker.wait(chunks(KNOCK))
        await waker.wait(chunks(KNOCK))

    asyncio.run(twice())
    assert detector.streams == 2


def test_a_failing_detector_is_named() -> None:
    with pytest.raises(WakeError, match=r"^wake word detection failed: bad model$"):
        woken(Knocks(fails=RuntimeError("bad model")), HUSH)


def test_a_recording_that_ends_fails() -> None:
    with pytest.raises(WakeError, match=r"^the microphone stopped$"):
        woken(Knocks(), HUSH, HUSH)
