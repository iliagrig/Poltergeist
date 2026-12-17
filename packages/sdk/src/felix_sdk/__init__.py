"""Plugin API for Felix Home."""

from felix_protocol import (
    SAMPLE_RATE,
    Actor,
    Arithmetic,
    Calculated,
    CannotCalculate,
    CurrentTime,
    DaysUntil,
    NoSuchTimer,
    NoTimers,
    Reply,
    SoonestTimerCancelled,
    TimeIn,
    TimerCancelled,
    TimerElapsed,
    TimersLeft,
    TimerStarted,
    WeekdayOf,
    WhichTimer,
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
    "Arithmetic",
    "Calculated",
    "CannotCalculate",
    "Command",
    "CommandError",
    "Context",
    "CurrentTime",
    "DaysUntil",
    "Embedder",
    "Job",
    "Jobs",
    "LanguageDetector",
    "NoSuchTimer",
    "NoTimers",
    "Plugin",
    "Reply",
    "SoonestTimerCancelled",
    "SpeechToText",
    "TextToSpeech",
    "TimeIn",
    "TimerCancelled",
    "TimerElapsed",
    "TimerStarted",
    "TimersLeft",
    "Transcript",
    "VoiceActivityDetector",
    "WeekdayOf",
    "WhichTimer",
    "secret",
]
