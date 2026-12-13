import asyncio
import io
import sys
import threading
from collections.abc import (
    AsyncIterable,
    AsyncIterator,
    Callable,
    Collection,
    Iterable,
    Iterator,
    Mapping,
)

import pytest

from poltergeist_hub.adapters import cli
from poltergeist_hub.application.assistant import Answer, Assistant
from poltergeist_hub.application.commands import CommandRegistry
from poltergeist_hub.application.intents import Intent
from poltergeist_hub.application.replies import Arg, Replies
from poltergeist_hub.application.voice import (
    LONGEST,
    WAIT,
    SilentMicrophoneError,
    Voice,
    VoiceError,
    whole_samples,
)
from poltergeist_protocol import Actor
from poltergeist_sdk import SAMPLE_RATE, Plugin, Transcript, VoiceActivityDetector

ANN = Actor(node="test", user="ann")
TICK = Transcript("tick", "ru")
SPEECH = b"\x7f\x00" * (SAMPLE_RATE // 10)
"""0.1 s, loud."""
HUSH = b"\x01\x00" * (SAMPLE_RATE // 10)
"""0.1 s, quiet: no speech, but a mic that works."""


class Packs:
    languages = frozenset({"en", "ru"})

    def say(self, language: str, message: str, _: Mapping[str, Arg]) -> str:
        return f"{language} {message}"


class Tick:
    async def match(self, text: str) -> Intent | None:
        return Intent("clock.tick") if text == "tick" else None


def assistant() -> Assistant:
    plugin = Plugin("clock")

    @plugin.command()
    async def tick() -> None:
        pass

    replies = Replies(Packs(), default="en", zone=None)
    return Assistant(Tick(), CommandRegistry(plugin.commands.values()), replies)


class Ears:
    """Hears `heard` in whatever audio, and remembers it."""

    def __init__(self, heard: Transcript | Exception) -> None:
        self.heard = heard
        self.audio = b""
        self.among: frozenset[str] = frozenset()

    async def transcribe(self, audio: AsyncIterable[bytes], among: Collection[str]) -> Transcript:
        self.audio = b"".join([chunk async for chunk in audio])
        self.among = frozenset(among)
        if isinstance(self.heard, Exception):
            raise self.heard
        return self.heard


class Mouth:
    """Speaks each word of a text as an odd-sized chunk, so samples straddle chunks."""

    sample_rate = 24_000

    def __init__(self, fails: bool = False) -> None:
        self.fails = fails

    async def synthesize(self, text: str, language: str) -> AsyncIterator[bytes]:
        if self.fails:
            raise RuntimeError("quota exceeded")
        for word in f"{language}|{text}".split():
            yield word.encode() + b"."


class Speaker:
    def __init__(self) -> None:
        self.played: list[tuple[list[bytes], int]] = []

    async def play(self, audio: AsyncIterable[bytes], sample_rate: int) -> None:
        self.played.append(([chunk async for chunk in audio], sample_rate))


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


def voice(
    heard: Transcript | Exception = TICK,
    mouth: Mouth | None = None,
    vad: VoiceActivityDetector | None = None,
) -> tuple[Voice, Ears, Speaker]:
    ears, speaker = Ears(heard), Speaker()
    return Voice(assistant(), ears, mouth or Mouth(), speaker, vad, pause=0.5), ears, speaker


async def chunks(*recorded: bytes) -> AsyncIterator[bytes]:
    for chunk in recorded:
        yield chunk


def test_a_phrase_is_heard_among_the_packs_languages() -> None:
    turn, ears, _ = voice()
    assert asyncio.run(turn.hear(chunks(b"\x01\x00", b"\x02\x00"))) == Transcript("tick", "ru")
    assert ears.audio == b"\x01\x00\x02\x00"
    assert ears.among == {"en", "ru"}


def test_the_answer_is_in_the_heard_language_and_said_in_the_answers() -> None:
    turn, _, speaker = voice()
    answer = asyncio.run(turn.answer(Transcript("tick", "ru"), actor=ANN))
    assert answer == Answer("ru done", "ru")
    asyncio.run(turn.say(Answer("ru done", "de")))
    [(audio, rate)] = speaker.played
    assert b"".join(audio) == b"de|ru.done", "the half sample at the end is dropped"
    assert rate == 24_000
    assert all(len(chunk) % 2 == 0 for chunk in audio)


@pytest.mark.parametrize(
    ("recorded", "pieces"),
    [
        ([b"\x01", b"\x02\x03", b"\x04"], [b"\x01\x02", b"\x03\x04"]),
        ([b"\x01\x02\x03"], [b"\x01\x02"]),
        ([], []),
    ],
)
def test_speech_reaches_the_speaker_in_whole_samples(
    recorded: list[bytes], pieces: list[bytes]
) -> None:
    async def run() -> list[bytes]:
        return [piece async for piece in whole_samples(chunks(*recorded))]

    assert asyncio.run(run()) == pieces


def test_a_failing_stage_is_named() -> None:
    turn, _, _ = voice(RuntimeError("invalid key"))
    with pytest.raises(VoiceError, match="speech to text failed: invalid key"):
        asyncio.run(turn.hear(chunks(b"\x01\x00")))
    turn, _, _ = voice(mouth=Mouth(fails=True))
    with pytest.raises(VoiceError, match="text to speech failed: quota exceeded"):
        asyncio.run(turn.say(Answer("en done", "en")))


def test_only_zeros_mean_a_blocked_microphone() -> None:
    turn, _, _ = voice(Transcript("", None))
    with pytest.raises(SilentMicrophoneError):
        asyncio.run(turn.hear(chunks(bytes(3200), bytes(3200))))
    assert asyncio.run(turn.hear(chunks())) == Transcript("", None), "no audio isn't silence"


@pytest.mark.parametrize(
    ("recorded", "sent"),
    [
        ([SPEECH, *[HUSH] * 8], [SPEECH, *[HUSH] * 5]),
        ([SPEECH, *[HUSH] * 4, SPEECH, *[HUSH] * 8], [SPEECH, *[HUSH] * 4, SPEECH, *[HUSH] * 5]),
        ([HUSH] * 80, [HUSH] * round(WAIT * 10)),
        ([SPEECH] * 200, [SPEECH] * round(LONGEST * 10)),
        ([HUSH, SPEECH], [HUSH, SPEECH]),
    ],
    ids=["a pause", "a shorter pause goes on", "nothing said", "the longest", "the audio ends"],
)
def test_a_phrase_ends_on(recorded: list[bytes], sent: list[bytes]) -> None:
    turn, ears, _ = voice(vad=Loudness())
    assert asyncio.run(turn.hear(chunks(*recorded))) == TICK
    assert ears.audio == b"".join(sent)


def test_without_a_voice_activity_detector_the_phrase_lasts_as_long_as_its_audio() -> None:
    turn, ears, _ = voice()
    assert not turn.ends_on_pause
    asyncio.run(turn.hear(chunks(SPEECH, *[HUSH] * 80)))
    assert len(ears.audio) == len(SPEECH) + len(HUSH) * 80


def test_a_failing_voice_activity_detector_is_named() -> None:
    turn, _, _ = voice(vad=Loudness(fails=RuntimeError("no model")))
    with pytest.raises(VoiceError, match=r"^voice activity detection failed: no model$"):
        asyncio.run(turn.hear(chunks(SPEECH)))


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


def console(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    turn: Voice,
    keys: str,
    recorded: Iterable[bytes] = (b"\x01\x00",),
) -> tuple[str, str]:
    monkeypatch.setattr(sys, "stdin", io.StringIO(keys))
    asyncio.run(cli.voice(turn, lambda: Recording(recorded), actor=ANN))
    return capsys.readouterr()


def test_enter_starts_and_ends_a_phrase(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    turn, _, speaker = voice()
    out, err = console(monkeypatch, capsys, turn, "\n\n")
    assert out == "Enter: talk, Enter again: done, Ctrl-D: quit\nlistening…\n> tick\nru done\n"
    assert err == ""
    assert len(speaker.played) == 1


def test_a_failed_turn_is_reported_and_the_next_one_runs(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    turn, _, _ = voice(RuntimeError("invalid key"))
    out, err = console(monkeypatch, capsys, turn, "\n\n\n\n")
    assert out.count("listening…") == 2
    assert err == "polter: speech to text failed: invalid key\n" * 2


def test_nothing_heard_gets_no_answer(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    turn, _, speaker = voice(Transcript("", None))
    out, _ = console(monkeypatch, capsys, turn, "\n\n")
    assert out.endswith("listening…\n(nothing heard)\n")
    assert speaker.played == []


def test_a_blocked_microphone_on_a_mac_says_where_to_allow_it(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(sys, "platform", "darwin")
    turn, _, _ = voice(Transcript("", None))
    _, err = console(monkeypatch, capsys, turn, "\n\n", recorded=[bytes(3200)])
    assert err == (
        "polter: the microphone sent only silence: "
        "allow it in System Settings → Privacy & Security → Microphone\n"
    )


def test_ctrl_d_while_listening_ends_after_the_turn(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    turn, _, _ = voice()
    out, _ = console(monkeypatch, capsys, turn, "\n")
    assert out.endswith("listening…\n> tick\nru done\n")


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
    turn, _, speaker = voice(vad=Loudness())
    recorded = [SPEECH, *[HUSH] * 5]

    def record() -> Recording:
        return Recording(recorded, on_stop=keyboard.stopped.release)

    asyncio.run(cli.voice(turn, record, actor=ANN))
    out, err = capsys.readouterr()
    assert out == "Enter: talk, a pause: done, Ctrl-D: quit\n" + "listening…\n> tick\nru done\n" * 2
    assert err == ""
    assert len(speaker.played) == 2


def test_enter_ends_a_phrase_before_the_pause(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    turn, ears, _ = voice(vad=Loudness())
    out, _ = console(monkeypatch, capsys, turn, "\n\n", recorded=[SPEECH])
    assert out.endswith("listening…\n> tick\nru done\n")
    assert ears.audio == SPEECH


def test_a_microphone_that_cant_open_is_reported(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    def no_mic() -> Recording:
        raise OSError("no input device")

    monkeypatch.setattr(sys, "stdin", io.StringIO("\n"))
    turn, _, _ = voice()
    asyncio.run(cli.voice(turn, no_mic, actor=ANN))
    assert capsys.readouterr().err == "polter: the microphone failed: no input device\n"
