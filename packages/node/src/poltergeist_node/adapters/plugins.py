"""The provider the node takes for each port it uses. See docs/adr/0008."""

from collections.abc import Sequence
from typing import Final

from poltergeist_runtime.config import Config
from poltergeist_runtime.plugins import StartupError, create, require_provider
from poltergeist_sdk import Plugin, VoiceActivityDetector

PORTS: Final = frozenset({VoiceActivityDetector})
"""The node runs only plugins that provide one of these; the hub runs the rest."""


def start_voice_activity_detector(
    plugins: Sequence[Plugin], config: Config
) -> VoiceActivityDetector:
    """The node runs without it, ending each phrase on Enter: the caller warns why."""
    chosen = require_provider(plugins, config, VoiceActivityDetector, "poltergeist-vad-silero")
    if isinstance(vad := create(chosen, config), VoiceActivityDetector):
        return vad
    raise StartupError(
        f"voice activity detector {chosen[0]} doesn't implement VoiceActivityDetector"
    )
