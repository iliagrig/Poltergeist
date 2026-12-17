"""Plugin API for Felix Home."""

from felix_protocol import SAMPLE_RATE, Actor, CurrentTime, Reply, TimerElapsed, TimerStarted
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
    "Plugin",
    "Reply",
    "SpeechToText",
    "TextToSpeech",
    "TimerElapsed",
    "TimerStarted",
    "Transcript",
    "VoiceActivityDetector",
    "secret",
]
