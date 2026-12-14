from collections.abc import Callable

import pytest

from poltergeist_node.adapters.plugins import start_voice_activity_detector
from poltergeist_node.application.config import load
from poltergeist_runtime.plugins import StartupError
from poltergeist_sdk import Plugin, VoiceActivityDetector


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
        match=r"^no voice activity detector installed: install poltergeist-vad-silero$",
    ):
        start_voice_activity_detector([], load([], {}, {}))
