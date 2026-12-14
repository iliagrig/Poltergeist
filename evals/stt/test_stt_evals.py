"""Hearing real speech: STT words, language, latency; VAD cut-offs.

See docs/architecture/voice.md#evals. Live evals call paid APIs and download data:
`uv run poe evals-stt` runs them, `poe check` doesn't.
"""

import asyncio
import os
import re
import statistics
import struct
import tarfile
import time
import urllib.request
from array import array
from collections.abc import AsyncIterator, Sequence
from dataclasses import dataclass
from functools import cache
from importlib.metadata import entry_points
from pathlib import Path

import pytest

from poltergeist_hub.adapters.fluent_packs import FluentPacks
from poltergeist_hub.adapters.plugins import start_language_detector
from poltergeist_hub.application.assistant import language_of
from poltergeist_hub.application.config import Config, load
from poltergeist_hub.bootstrap import PACKS
from poltergeist_node.application.listening import until_pause
from poltergeist_protocol import LONGEST_PHRASE
from poltergeist_runtime.files import read_env
from poltergeist_runtime.plugins import ENTRY_POINT_GROUP, load_plugins
from poltergeist_sdk import (
    SAMPLE_RATE,
    LanguageDetector,
    Plugin,
    SpeechToText,
    Transcript,
    VoiceActivityDetector,
)

LANGUAGES = sorted(FluentPacks(PACKS).languages)
FLEURS = {"en": "en_us", "ru": "ru_ru"}
"""FLEURS' config per language pack."""
REVISION = "70bb2e84b976b7e960aa89f1c648e09c59f894dd"
COUNT = 20
"""Clips per language: a sample, not the whole test set of 650-780."""
WER_LIMIT = 0.10
PAUSES = (0.3, 0.5, 0.8)
CHUNK = SAMPLE_RATE // 10 * 2
"""0.1 s of 16-bit audio, as the mic sends it."""
PACED = 2.0
"""Seconds at the end of a clip sent like a mic: the rest goes at once, with the same latency."""


@dataclass(frozen=True)
class Clip:
    name: str
    text: str
    audio: bytes
    """16-bit mono PCM at `SAMPLE_RATE`."""


# FLEURS: downloaded once, the first clips of each test archive only


@cache
def clips(language: str) -> list[Clip]:
    folder = _cache() / "evals" / "fleurs" / REVISION[:12] / FLEURS[language]
    if len(list(folder.glob("*.pcm"))) < COUNT:
        _download(FLEURS[language], folder)
    texts = {}
    for line in (folder / "test.tsv").read_text("utf-8").splitlines():
        columns = line.split("\t")
        texts[Path(columns[1]).stem] = columns[2]
    audio = sorted(folder.glob("*.pcm"))[:COUNT]
    return [Clip(path.stem, texts[path.stem], path.read_bytes()) for path in audio]


def _cache() -> Path:
    return Path(os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache") / "poltergeist"


def _download(config: str, folder: Path) -> None:
    """The archive is 290-430 MB; reading stops after `COUNT` clips, ~10 MB in."""
    url = f"https://huggingface.co/datasets/google/fleurs/resolve/{REVISION}/data/{config}"
    folder.mkdir(parents=True, exist_ok=True)
    with urllib.request.urlopen(f"{url}/test.tsv") as response:  # noqa: S310 - a fixed https URL
        (folder / "test.tsv").write_bytes(response.read())
    saved = 0
    with (
        urllib.request.urlopen(f"{url}/audio/test.tar.gz") as response,  # noqa: S310
        tarfile.open(fileobj=response, mode="r|gz") as archive,
    ):
        for member in archive:
            name = Path(member.name)
            # Downloaded names are untrusted: only digits make a file name here.
            if not (member.isfile() and name.suffix == ".wav" and name.stem.isdigit()):
                continue
            wav = archive.extractfile(member)
            assert wav, member.name
            partial = folder / f"{name.stem}.part"
            partial.write_bytes(pcm16(wav.read()))
            partial.rename(folder / f"{name.stem}.pcm")
            saved += 1
            if saved == COUNT:
                return


def pcm16(wav: bytes) -> bytes:
    """FLEURS' 32-bit float WAV as 16-bit PCM."""
    position, form, data = 12, None, b""
    while position + 8 <= len(wav):
        kind, size = wav[position : position + 4], struct.unpack_from("<I", wav, position + 4)[0]
        body = wav[position + 8 : position + 8 + size]
        if kind == b"fmt ":
            form = struct.unpack_from("<HHI", body)
        elif kind == b"data":
            data = body
        position += 8 + size + size % 2
    if form != (3, 1, SAMPLE_RATE):
        raise ValueError(f"not float mono at {SAMPLE_RATE} Hz: format, channels, rate {form}")
    samples = array("f", data[: len(data) - len(data) % 4])  # little-endian, as Macs and Pis are
    return array("h", (round(max(-1.0, min(1.0, x)) * 32767) for x in samples)).tobytes()


# Measures


def words(text: str) -> list[str]:
    """Lowercased, without punctuation, ё as е: the rest is a real difference."""  # noqa: RUF002
    text = text.lower().replace("ё", "е").replace("\u2019", "'")  # noqa: RUF001 - Cyrillic
    return re.findall(r"\w+(?:'\w+)*", text)


def word_errors(reference: Sequence[str], heard: Sequence[str]) -> int:
    """Edit distance in words: substitutions, deletions and insertions."""
    row = list(range(len(heard) + 1))
    for i, word in enumerate(reference, 1):
        diagonal, row[0] = row[0], i
        for j, other in enumerate(heard, 1):
            diagonal, row[j] = row[j], min(row[j] + 1, row[j - 1] + 1, diagonal + (word != other))
    return row[-1]


class Mic:
    """A clip as a mic would send it where latency is measured: the last `PACED` seconds."""

    def __init__(self, audio: bytes) -> None:
        self.audio = audio
        self.ended = 0.0

    async def __aiter__(self) -> AsyncIterator[bytes]:
        paced = max(0, len(self.audio) - int(PACED * SAMPLE_RATE) * 2)
        paced -= paced % CHUNK
        for start in range(0, paced, CHUNK):
            yield self.audio[start : start + CHUNK]
        clock = time.perf_counter()
        for start in range(paced, len(self.audio), CHUNK):
            due = clock + (start - paced + CHUNK) / 2 / SAMPLE_RATE
            await asyncio.sleep(due - time.perf_counter())
            yield self.audio[start : start + CHUNK]
        self.ended = time.perf_counter()


async def _chunks(audio: bytes) -> AsyncIterator[bytes]:
    for start in range(0, len(audio), CHUNK):
        yield audio[start : start + CHUNK]


@cache
def _setup() -> tuple[list[Plugin], Config]:
    """Every installed plugin, with default settings and the keys, not the user's file."""
    plugins = load_plugins(entry_points(group=ENTRY_POINT_GROUP))
    return plugins, load(plugins, {}, read_env(Path.cwd()), languages=LANGUAGES)


def _providers[P](port: type[P]) -> list[tuple[str, P]]:
    """Every installed one whose key is set."""
    plugins, config = _setup()
    found = []
    for plugin in plugins:
        if port in plugin.providers and plugin.name in config.plugins:
            provider = plugin.providers[port].create(config.plugins[plugin.name])
            assert isinstance(provider, port), plugin.name
            found.append((plugin.name, provider))
    offering = [plugin.name for plugin in plugins if port in plugin.providers]
    off = [f"{name} is off: {config.off[name]}" for name in offering if name in config.off]
    assert found, "; ".join(off) or f"no {port.__name__} installed"
    return found


# Evals


@pytest.mark.live
@pytest.mark.parametrize("language", LANGUAGES)
def test_speech_to_text(language: str, eval_report: list[str]) -> None:
    detector = start_language_detector(*_setup())
    for name, stt in _providers(SpeechToText):  # type: ignore[type-abstract]
        heard = asyncio.run(_transcribe(stt, clips(language)))
        errors = sum(word_errors(words(clip.text), words(got.text)) for clip, got, _ in heard)
        wer = errors / sum(len(words(clip.text)) for clip in clips(language))
        turns = [asyncio.run(_language(got, detector)) for _, got, _ in heard]
        wrong = [
            (clip.name, turn)
            for (clip, _, _), turn in zip(heard, turns, strict=True)
            if turn not in {None, language}
        ]
        unsure = turns.count(None)
        right = len(heard) - len(wrong) - unsure
        latency = [seconds for _, _, seconds in heard]
        eval_report.append(
            f"stt {name} {language}: {len(heard)} clips, WER {wer:.1%},"
            f" language {right} right, {len(wrong)} wrong, {unsure} unsure,"
            f" text {statistics.median(latency):.2f} s after the audio, at most {max(latency):.2f}"
        )
        assert not wrong, f"clip, turn's language: {wrong}"
        assert wer <= WER_LIMIT, f"{name} {language}: WER {wer:.1%}"


async def _language(transcript: Transcript, detector: LanguageDetector | None) -> str | None:
    """The turn's, as Polter picks it."""
    return await language_of(
        transcript.text,
        heard_in=transcript.language,
        detector=detector,
        among=frozenset(LANGUAGES),
    )


async def _transcribe(stt: SpeechToText, clips: list[Clip]) -> list[tuple[Clip, Transcript, float]]:
    heard = []
    try:
        for clip in clips:
            mic = Mic(clip.audio)
            transcript = await stt.transcribe(mic, LANGUAGES)
            heard.append((clip, transcript, time.perf_counter() - mic.ended))
    finally:
        if close := getattr(stt, "aclose", None):  # a plugin's sessions close in the background
            await close()
    return heard


@pytest.mark.live
@pytest.mark.parametrize("language", LANGUAGES)
def test_voice_activity_detection(language: str, eval_report: list[str]) -> None:
    short = [clip for clip in clips(language) if len(clip.audio) / 2 / SAMPLE_RATE < LONGEST_PHRASE]
    for name, vad in _providers(VoiceActivityDetector):  # type: ignore[type-abstract]
        cut = [sum(asyncio.run(_cut(vad, clip.audio, pause)) for clip in short) for pause in PAUSES]
        eval_report.append(
            f"vad {name} {language}: phrases cut by a"
            f" {' / '.join(map(str, PAUSES))} s pause:"
            f" {' / '.join(map(str, cut))} of {len(short)};"
            f" {COUNT - len(short)} over {LONGEST_PHRASE:.0f} s left out"
        )


async def _cut(vad: VoiceActivityDetector, audio: bytes, pause: float) -> bool:
    """Whether the phrase ends on a pause while speech is still to come."""
    sent = len([chunk async for chunk in until_pause(_chunks(audio), vad, pause)])
    speech = vad.listen()
    heard = [speech(audio[start : start + CHUNK]) for start in range(0, len(audio), CHUNK)]
    return any(heard[sent:])


# The measures themselves, offline: these run in `poe check`


def test_words_ignore_case_punctuation_and_yo() -> None:
    assert words("Ёлка, don\u2019t — 100%! one-hundred") == [
        "елка",
        "don't",
        "100",
        "one",
        "hundred",
    ]


@pytest.mark.parametrize(
    ("heard", "errors"),
    [("a b c", 0), ("a x c", 1), ("a c", 1), ("a b b c", 1), ("", 3), ("c b a", 2)],
)
def test_word_errors_count_each_edit(heard: str, errors: int) -> None:
    assert word_errors(["a", "b", "c"], heard.split()) == errors


def test_a_float_wav_becomes_16_bit_pcm() -> None:
    data = struct.pack("<4f", 0.0, 0.5, -1.0, 2.0)
    form = struct.pack("<HHIIHH", 3, 1, SAMPLE_RATE, SAMPLE_RATE * 4, 4, 32)
    chunks = b"fmt " + struct.pack("<I", 16) + form
    chunks += b"LIST" + struct.pack("<I", 3) + b"abc\0"  # an odd size is padded
    chunks += b"data" + struct.pack("<I", len(data)) + data
    wav = b"RIFF" + struct.pack("<I", 4 + len(chunks)) + b"WAVE" + chunks
    assert array("h", pcm16(wav)).tolist() == [0, 16384, -32767, 32767]
