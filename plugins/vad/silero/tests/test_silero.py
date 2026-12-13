import math
import random
from array import array
from functools import cache

import pytest

from poltergeist_sdk import SAMPLE_RATE, VoiceActivityDetector
from poltergeist_vad_silero import Silero, SileroConfig, plugin

CHUNK = SAMPLE_RATE // 10 * 2  # 0.1 s, as the mic sends it

FORMANTS = {
    "a": (730, 1090, 2440),
    "e": (530, 1840, 2480),
    "i": (270, 2290, 3010),
    "o": (570, 840, 2410),
    "u": (300, 870, 2240),
}


@cache
def vowels(text: str = "aiueoaeio") -> bytes:
    """A voice singing vowels, 0.22 s each: glottal pulses through the vowel's formants.

    Synthesized, so the repository holds no recordings.
    """
    noise = random.Random(0)
    length = int(SAMPLE_RATE * 0.22)
    samples: list[float] = []
    for vowel in text:
        phase, pulses = 0.0, []
        for i in range(length):
            vibrato = 1 + 0.1 * math.sin(2 * math.pi * 3 * i / SAMPLE_RATE)
            phase += 120 * vibrato * (1 + noise.gauss(0, 0.01)) / SAMPLE_RATE
            pulses.append(1.0 if phase >= 1 else 0.0)
            phase %= 1
        sound = pulses
        for formant in FORMANTS[vowel]:
            sound = resonate(sound, formant)
        samples += (s * math.sin(math.pi * i / length) ** 0.5 for i, s in enumerate(sound))
    peak = max(map(abs, samples))
    return array("h", (round(8000 * s / peak) for s in samples)).tobytes()


def resonate(sound: list[float], frequency: float, bandwidth: float = 90) -> list[float]:
    """A two-pole resonator: one formant of the vocal tract."""
    r = math.exp(-math.pi * bandwidth / SAMPLE_RATE)
    a1, a2 = 2 * r * math.cos(2 * math.pi * frequency / SAMPLE_RATE), -r * r
    out, y1, y2 = [], 0.0, 0.0
    for x in sound:
        y = (1 - r) * x + a1 * y1 + a2 * y2
        out.append(y)
        y1, y2 = y, y1
    return out


def noise(seconds: float) -> bytes:
    rng = random.Random(0)
    return array(
        "h", (round(rng.gauss(0, 2000)) for _ in range(int(SAMPLE_RATE * seconds)))
    ).tobytes()


def tone(seconds: float) -> bytes:
    wave = (
        8000 * math.sin(2 * math.pi * 440 * i / SAMPLE_RATE)
        for i in range(int(SAMPLE_RATE * seconds))
    )
    return array("h", map(round, wave)).tobytes()


def chunks(audio: bytes, size: int = CHUNK) -> list[bytes]:
    return [audio[i : i + size] for i in range(0, len(audio), size)]


def heard(audio: bytes, size: int = CHUNK, config: SileroConfig | None = None) -> list[bool]:
    speech = Silero(config or SileroConfig()).listen()
    return [speech(chunk) for chunk in chunks(audio, size)]


def test_the_plugin_provides_a_voice_activity_detector() -> None:
    detector = plugin.providers[VoiceActivityDetector].create(SileroConfig())
    assert isinstance(detector, VoiceActivityDetector)


@pytest.mark.parametrize(
    ("sound", "audio"),
    [("silence", bytes(SAMPLE_RATE * 2)), ("noise", noise(1)), ("a tone", tone(1))],
)
def test_no_speech_in(sound: str, audio: bytes) -> None:
    assert not any(heard(audio)), sound


def test_a_voice_is_speech_until_it_stops() -> None:
    verdicts = heard(vowels() + bytes(SAMPLE_RATE))
    assert any(verdicts[:20])
    assert not any(verdicts[-5:])


@pytest.mark.parametrize("size", [100, 777, 1024, 5000])
def test_any_chunk_size_hears_the_same_windows(size: int) -> None:
    """A chunk can end mid-window, even mid-sample: the rest waits for the next."""
    audio = vowels() + bytes(SAMPLE_RATE)
    assert any(heard(audio, size)) == any(heard(audio))
    assert not heard(audio, size)[-1]


def test_a_chunk_shorter_than_a_window_keeps_the_last_verdict() -> None:
    speech = Silero(SileroConfig()).listen()
    verdicts = [speech(chunk) for chunk in chunks(vowels())]
    assert speech(b"\0\0") == verdicts[-1]


def test_each_stream_starts_afresh() -> None:
    detector = Silero(SileroConfig())
    audio = vowels() + bytes(SAMPLE_RATE)
    first = detector.listen()
    alone = [first(chunk) for chunk in chunks(audio)]
    second, other = detector.listen(), detector.listen()
    together = []
    for chunk in chunks(audio):
        other(vowels()[:777])  # another stream, ending mid-window
        together.append(second(chunk))
    assert together == alone


def test_the_threshold_is_the_users() -> None:
    audio = vowels()
    assert any(heard(audio, config=SileroConfig(threshold=0.5)))
    assert not any(heard(audio, config=SileroConfig(threshold=0.99)))
