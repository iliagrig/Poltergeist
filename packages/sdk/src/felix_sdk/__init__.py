"""Plugin API for Felix Home."""

from felix_protocol import (
    SAMPLE_RATE,
    Actor,
    CurrentTime,
    NoTimers,
    Reply,
    TimerElapsed,
    TimersLeft,
    TimerStarted,
)
from felix_sdk.commands import Command, CommandError
from felix_sdk.context import Context
from felix_sdk.jobs import Job, Jobs
from felix_sdk.plugin import Plugin
from felix_sdk.providers import (
    Embedder,
    LanguageDetector,
    SpeechToText,
    TextToSpeech,
    Transcript,
    VoiceActivityDetector,
)
from felix_sdk.settings import secret

__all__ = [
    "SAMPLE_RATE",
    "Actor",
    "Command",
    "CommandError",
    "Context",
    "CurrentTime",
    "Embedder",
    "Job",
    "Jobs",
    "LanguageDetector",
    "NoTimers",
    "Plugin",
    "Reply",
    "SpeechToText",
    "TextToSpeech",
    "TimerElapsed",
    "TimerStarted",
    "TimersLeft",
    "Transcript",
    "VoiceActivityDetector",
    "secret",
]
