from collections.abc import Callable

import pytest

from felix_node.adapters.plugins import (
    start_voice_activity_detector,
    start_wake_word_detector,
)
from felix_node.application.config import load
from felix_runtime.plugins import StartupError
from felix_sdk import Plugin, VoiceActivityDetector, WakeWord, WakeWordDetector, Woke


class Ears:
    def listen(self) -> Callable[[bytes], bool]:
        return bool


def test_a_voice_activity_detector_starts_if_installed() -> None:
    plugin = Plugin("ears")

    @plugin.provider
    def vad() -> VoiceActivityDetector:
        return Ears()

    assert isinstance(start_voice_activity_detector([plugin], load([plugin], {}, {})), Ears)
    with pytest.raises(
        StartupError,
        match=r"^no voice activity detector installed: install felix-vad-silero$",
    ):
        start_voice_activity_detector([], load([], {}, {}))


class Knock:
    word = WakeWord(spellings=("knock",), pre_roll=0.5)

    def listen(self) -> Callable[[bytes], Woke | None]:
        return lambda _: None


def test_a_wake_word_detector_starts_unless_turned_off() -> None:
    plugin = Plugin("knock")

    @plugin.provider
    def wakes() -> WakeWordDetector:
        return Knock()

    assert isinstance(start_wake_word_detector([plugin], load([plugin], {}, {})), Knock)
    off = load([plugin], {"plugins": {"knock": {"enabled": False}}}, {})
    assert start_wake_word_detector([plugin], off) is None
    with pytest.raises(
        StartupError, match=r"^no wake word detector installed: install felix-wakeword-livekit$"
    ):
        start_wake_word_detector([], load([], {}, {}))
