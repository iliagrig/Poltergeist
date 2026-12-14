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
from functools import partial

import pytest

from poltergeist_hub.adapters import cli
from poltergeist_hub.application.assistant import Answer, Assistant
from poltergeist_hub.application.commands import CommandRegistry
from poltergeist_hub.application.intents import Intent
from poltergeist_hub.application.listening import WAIT, Listener
from poltergeist_hub.application.replies import Arg, Replies
from poltergeist_hub.application.voice import Voice, VoiceError, whole_samples
from poltergeist_protocol import LONGEST_PHRASE, Actor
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
    def __init__(self, fails: Exception | None = None) -> None:
        self.fails = fails
        self.played: list[tuple[list[bytes], int]] = []

    async def play(self, audio: AsyncIterable[bytes], sample_rate: int) -> None:
        if self.fails:
            raise self.fails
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


def voice(heard: Transcript | Exception = TICK, mouth: Mouth | None = None) -> tuple[Voice, Ears]:
    ears = Ears(heard)
    return Voice(assistant(), ears, mouth or Mouth()), ears


def listener(vad: VoiceActivityDetector | None = None) -> Listener:
    return Listener(vad, pause=0.5)


async def chunks(*recorded: bytes) -> AsyncIterator[bytes]:
    for chunk in recorded:
        yield chunk


def collected(audio: AsyncIterable[bytes]) -> list[bytes]:
    async def collect() -> list[bytes]:
        return [chunk async for chunk in audio]

    return asyncio.run(collect())


def test_a_phrase_is_heard_among_the_packs_languages() -> None:
    turn, ears = voice()
    assert asyncio.run(turn.hear(chunks(b"\x01\x00", b"\x02\x00"))) == Transcript("tick", "ru")
    assert ears.audio == b"\x01\x00\x02\x00"
    assert ears.among == {"en", "ru"}


def test_the_answer_is_in_the_heard_language_and_spoken_in_the_answers() -> None:
    turn, _ = voice()
    answer = asyncio.run(turn.answer(Transcript("tick", "ru"), actor=ANN))
    assert answer == Answer("ru done", "ru")
    audio = collected(turn.speak(Answer("ru done", "de")))
    assert b"".join(audio) == b"de|ru.done", "the half sample at the end is dropped"
    assert turn.sample_rate == 24_000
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
    assert collected(whole_samples(chunks(*recorded))) == pieces


def test_a_failing_stage_is_named() -> None:
    turn, _ = voice(RuntimeError("invalid key"))
    with pytest.raises(VoiceError, match="speech to text failed: invalid key"):
        asyncio.run(turn.hear(chunks(b"\x01\x00")))
    turn, _ = voice(mouth=Mouth(fails=True))
    with pytest.raises(VoiceError, match="text to speech failed: quota exceeded"):
        collected(turn.speak(Answer("en done", "en")))


@pytest.mark.parametrize(
    ("recorded", "silent"),
    [([bytes(3200), bytes(3200)], True), ([bytes(3200), HUSH], False), ([], False)],
    ids=["only zeros", "a quiet room", "no audio"],
)
def test_only_zeros_mean_a_blocked_microphone(recorded: list[bytes], silent: bool) -> None:
    phrase = listener().phrase(chunks(*recorded))
    collected(phrase)
    assert phrase.silent == silent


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
    assert collected(listener(Loudness()).phrase(chunks(*recorded))) == sent


def test_without_a_voice_activity_detector_the_phrase_lasts_as_long_as_its_recording() -> None:
    assert not listener().ends_on_pause
    assert len(collected(listener().phrase(chunks(SPEECH, *[HUSH] * 80)))) == 81


def test_a_failing_voice_activity_detector_is_named() -> None:
    turn, _ = voice()
    phrase = listener(Loudness(fails=RuntimeError("no model"))).phrase(chunks(SPEECH))
    with pytest.raises(VoiceError, match=r"^voice activity detection failed: no model$"):
        asyncio.run(turn.hear(phrase))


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


def console(  # noqa: PLR0913 - what each test varies
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    turn: Voice,
    keys: str,
    recorded: Iterable[bytes] = (b"\x01\x00",),
    *,
    vad: VoiceActivityDetector | None = None,
    speaker: Speaker | None = None,
) -> tuple[str, str]:
    monkeypatch.setattr(sys, "stdin", io.StringIO(keys))
    record = partial(Recording, recorded)
    asyncio.run(cli.voice(turn, listener(vad), speaker or Speaker(), record, actor=ANN))
    return capsys.readouterr()


def test_enter_starts_and_ends_a_phrase(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    speaker = Speaker()
    out, err = console(monkeypatch, capsys, voice()[0], "\n\n", speaker=speaker)
    assert out == "Enter: talk, Enter again: done, Ctrl-D: quit\nlistening…\n> tick\nru done\n"
    assert err == ""
    assert speaker.played == [([b"ru|ru.", b"done"], 24_000)]


def test_a_failed_turn_is_reported_and_the_next_one_runs(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    turn, _ = voice(RuntimeError("invalid key"))
    out, err = console(monkeypatch, capsys, turn, "\n\n\n\n")
    assert out.count("listening…") == 2
    assert err == "polter: speech to text failed: invalid key\n" * 2


def test_a_failing_speaker_is_named(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    speaker = Speaker(fails=OSError("no output device"))
    _, err = console(monkeypatch, capsys, voice()[0], "\n\n", speaker=speaker)
    assert err == "polter: text to speech failed: no output device\n"


def test_nothing_heard_gets_no_answer(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    speaker = Speaker()
    out, _ = console(monkeypatch, capsys, voice(Transcript("", None))[0], "\n\n", speaker=speaker)
    assert out.endswith("listening…\n(nothing heard)\n")
    assert speaker.played == []


def test_a_blocked_microphone_on_a_mac_says_where_to_allow_it(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(sys, "platform", "darwin")
    turn, _ = voice(Transcript("", None))
    _, err = console(monkeypatch, capsys, turn, "\n\n", recorded=[bytes(3200)])
    assert err == (
        "polter: the microphone sent only silence: "
        "allow it in System Settings → Privacy & Security → Microphone\n"
    )


def test_ctrl_d_while_listening_ends_after_the_turn(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    out, _ = console(monkeypatch, capsys, voice()[0], "\n")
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
    speaker = Speaker()
    recorded = [SPEECH, *[HUSH] * 5]

    def record() -> Recording:
        return Recording(recorded, on_stop=keyboard.stopped.release)

    asyncio.run(cli.voice(voice()[0], listener(Loudness()), speaker, record, actor=ANN))
    out, err = capsys.readouterr()
    assert out == "Enter: talk, a pause: done, Ctrl-D: quit\n" + "listening…\n> tick\nru done\n" * 2
    assert err == ""
    assert len(speaker.played) == 2


def test_enter_ends_a_phrase_before_the_pause(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    turn, ears = voice()
    out, _ = console(monkeypatch, capsys, turn, "\n\n", recorded=[SPEECH], vad=Loudness())
    assert out.endswith("listening…\n> tick\nru done\n")
    assert ears.audio == SPEECH


def test_a_microphone_that_cant_open_is_reported(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    def no_mic() -> Recording:
        raise OSError("no input device")

    monkeypatch.setattr(sys, "stdin", io.StringIO("\n"))
    asyncio.run(cli.voice(voice()[0], listener(), Speaker(), no_mic, actor=ANN))
    assert capsys.readouterr().err == "polter: the microphone failed: no input device\n"
