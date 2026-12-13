"""Plugin API for Poltergeist."""

from poltergeist_protocol import Actor, CurrentTime, Reply
from poltergeist_sdk.commands import Command, CommandError
from poltergeist_sdk.context import Context
from poltergeist_sdk.plugin import Plugin
from poltergeist_sdk.providers import Embedder, LanguageDetector
from poltergeist_sdk.settings import secret

__all__ = [
    "Actor",
    "Command",
    "CommandError",
    "Context",
    "CurrentTime",
    "Embedder",
    "LanguageDetector",
    "Plugin",
    "Reply",
    "secret",
]
