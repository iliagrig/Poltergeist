from collections.abc import Callable

import pytest

from felix_node.adapters.plugins import start_voice_activity_detector
from felix_node.application.config import load
from felix_runtime.plugins import StartupError
from felix_sdk import Plugin, VoiceActivityDetector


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
