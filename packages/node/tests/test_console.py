import asyncio
import io
import sys
import threading
from collections.abc import AsyncIterable, AsyncIterator, Callable, Iterable, Iterator
from functools import partial

import pytest

from felix_node.adapters import console
from felix_node.application.listening import Listener
from felix_node.application.talk import HubUnreachableError, Outcome, Speaker
from felix_protocol import SAMPLE_RATE, Wake

SPEECH = b"\x7f\x00" * (SAMPLE_RATE // 10)
HUSH = b"\x01\x00" * (SAMPLE_RATE // 10)


class Loudness:
    def __init__(self, fails: Exception | None = None) -> None:
        self.fails = fails

    def listen(self) -> Callable[[bytes], bool]:
        def speech(chunk: bytes) -> bool:
            if self.fails:
                raise self.fails
            return max(chunk, default=0) >= 0x40

        return speech


class Hub:
    """Hears each phrase whole, then ends the turn with `outcome`."""

    def __init__(
        self, outcome: Outcome | Exception = Outcome.ANSWERED, *, online: bool = True
    ) -> None:
        self.outcome = outcome
        self.online = online
        self.heard: list[bytes] = []
        self.announcing = False
        """An announcement plays until the first phrase would record it."""
        self.events: list[str] = []
        self.wakes: list[Wake | None] = []

    async def quiet(self) -> None:
        if self.announcing:
            await asyncio.sleep(0.05)
            self.events.append("announcement heard")
            self.announcing = False

    async def turn(
        self, phrase: AsyncIterable[bytes], speaker: Speaker, *, wake: Wake | None = None
    ) -> Outcome:
        self.wakes.append(wake)
        if self.outcome is Outcome.FAILED:
            return Outcome.FAILED  # as the hub does when speech to text fails mid-phrase
        self.heard.append(b"".join([chunk async for chunk in phrase]))
        if isinstance(self.outcome, Exception):
            raise self.outcome
        if self.outcome is Outcome.ANSWERED:
            await speaker.play(chunks(b"answer"), 24_000)
        return self.outcome


class Speakers:
    def __init__(self) -> None:
        self.played: list[bytes] = []

    async def play(self, audio: AsyncIterable[bytes], sample_rate: int) -> None:  # noqa: ARG002 - the port's signature
        self.played.append(b"".join([chunk async for chunk in audio]))


class Recording:
    """What the mic records before `stop`."""

    def __init__(self, recorded: Iterable[bytes], on_stop: Callable[[], object] = list) -> None:
        self.recorded = list(recorded)
        self.stopped = asyncio.Event()
        self.on_stop = on_stop

    def stop(self) -> None:
        self.stopped.set()
        self.on_stop()

    async def __aiter__(self) -> AsyncIterator[bytes]:
        for chunk in self.recorded:
            yield chunk
        await self.stopped.wait()


async def chunks(*recorded: bytes) -> AsyncIterator[bytes]:
    for chunk in recorded:
        yield chunk


def talk(  # noqa: PLR0913 - what each test varies
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    hub: Hub,
    keys: str,
    recorded: Iterable[bytes] = (b"\x01\x00",),
    *,
    speaker: Speakers | None = None,
    vad: Loudness | None = None,
) -> tuple[str, str]:
    monkeypatch.setattr(sys, "stdin", io.StringIO(keys))
    listener = Listener(vad, pause=0.5)
    record = partial(Recording, recorded)
    asyncio.run(console.talk(hub, listener, speaker or Speakers(), record))
    return capsys.readouterr()


def test_enter_starts_and_ends_a_phrase_and_the_answer_plays(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    hub, speaker = Hub(), Speakers()
    out, err = talk(monkeypatch, capsys, hub, "\n\n", speaker=speaker)
    assert out == "Enter: talk, Enter again: done, Ctrl-D: quit\nlistening…\n"
    assert err == ""
    assert hub.heard == [b"\x01\x00"]
    assert speaker.played == [b"answer"]


@pytest.mark.parametrize(
    ("hub", "keys", "said"),
    [
        (Hub(Outcome.NOTHING_HEARD), "\n\n", ("(nothing heard)\n", "")),
        # One Enter: the hub ends a failed turn itself, and a second Enter would start another.
        (
            Hub(Outcome.FAILED),
            "\n",
            ("", "felix-node: the hub couldn't answer; its console says why\n"),
        ),
        (
            Hub(HubUnreachableError("no pong within 3 s")),
            "\n\n",
            ("", "felix-node: hub unreachable: no pong within 3 s\n"),
        ),
    ],
    ids=["nothing heard", "the hub failed", "the link was lost"],
)
def test_a_turn_without_an_answer_says_why(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    hub: Hub,
    keys: str,
    said: tuple[str, str],
) -> None:
    out, err = talk(monkeypatch, capsys, hub, keys)
    assert out.removeprefix("Enter: talk, Enter again: done, Ctrl-D: quit\nlistening…\n") == said[0]
    assert err == said[1]


def test_offline_enter_says_the_hub_is_unreachable_without_recording(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    def no_mic() -> Recording:
        raise AssertionError("recorded")

    monkeypatch.setattr(sys, "stdin", io.StringIO("\n"))
    asyncio.run(console.talk(Hub(online=False), Listener(None, pause=0.5), Speakers(), no_mic))
    assert capsys.readouterr().err == "felix-node: hub unreachable\n"


def test_a_blocked_microphone_on_a_mac_says_where_to_allow_it(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(sys, "platform", "darwin")
    _, err = talk(monkeypatch, capsys, Hub(Outcome.NOTHING_HEARD), "\n\n", [bytes(3200)])
    assert err == (
        "felix-node: the microphone sent only silence: "
        "allow it in System Settings → Privacy & Security → Microphone\n"
    )


def test_a_microphone_that_cant_open_is_reported(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    def no_mic() -> Recording:
        raise OSError("no input device")

    monkeypatch.setattr(sys, "stdin", io.StringIO("\n"))
    asyncio.run(console.talk(Hub(), Listener(None, pause=0.5), Speakers(), no_mic))
    assert capsys.readouterr().err == "felix-node: the microphone failed: no input device\n"


def test_a_failing_voice_activity_detector_is_reported(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    vad = Loudness(fails=RuntimeError("no model"))
    # One Enter: the failure ends the turn, and a second Enter would start another.
    _, err = talk(monkeypatch, capsys, Hub(), "\n", [SPEECH], vad=vad)
    assert err == "felix-node: voice activity detection failed: no model\n"


def test_ctrl_d_while_listening_ends_after_the_turn(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    speaker = Speakers()
    out, _ = talk(monkeypatch, capsys, Hub(), "\n", speaker=speaker)
    assert out.endswith("listening…\n")
    assert speaker.played == [b"answer"]


def test_a_turn_the_hub_ends_early_stops_the_recording(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    _, err = talk(monkeypatch, capsys, Hub(Outcome.FAILED), "\n", [SPEECH])
    assert err == "felix-node: the hub couldn't answer; its console says why\n"


class Keyboard:
    """Presses Enter `times`, each after the mic stopped: a pause, not a key, ends each phrase."""

    def __init__(self, times: int) -> None:
        self.times = times
        self.stopped = threading.Semaphore(0)

    def __iter__(self) -> Iterator[str]:
        for _ in range(self.times):
            yield "\n"
            self.stopped.acquire(timeout=5)


def test_a_pause_ends_the_phrase_and_the_next_enter_starts_another(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    keyboard = Keyboard(times=2)
    monkeypatch.setattr(sys, "stdin", keyboard)
    hub = Hub()
    recorded = [SPEECH, *[HUSH] * 5]

    def record() -> Recording:
        return Recording(recorded, on_stop=keyboard.stopped.release)

    asyncio.run(console.talk(hub, Listener(Loudness(), pause=0.5), Speakers(), record))
    out, err = capsys.readouterr()
    assert out == "Enter: talk, a pause: done, Ctrl-D: quit\n" + "listening…\n" * 2
    assert err == ""
    assert hub.heard == [b"".join(recorded)] * 2


def test_enter_during_an_announcement_records_once_its_heard(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    hub = Hub()
    hub.announcing = True

    def record() -> Recording:
        hub.events.append("recording")
        return Recording([b"\x01\x00"])

    monkeypatch.setattr(sys, "stdin", io.StringIO("\n\n"))
    asyncio.run(console.talk(hub, Listener(None, pause=0.5), Speakers(), record))
    capsys.readouterr()
    assert hub.events == ["announcement heard", "recording"]


def test_enter_ends_a_phrase_before_the_pause(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    hub = Hub()
    talk(monkeypatch, capsys, hub, "\n\n", [SPEECH], vad=Loudness())
    assert hub.heard == [SPEECH]
