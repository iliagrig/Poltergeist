import logging
from dataclasses import dataclass

from poltergeist_hub.application.commands import CommandRegistry
from poltergeist_hub.application.intents import IntentMatcher
from poltergeist_hub.application.replies import Replies
from poltergeist_protocol import Actor
from poltergeist_sdk import LanguageDetector

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class TurnContext:
    actor: Actor


@dataclass(frozen=True)
class Answer:
    text: str
    language: str
    """Of the pack the text comes from, so speech says it in that language."""


class Assistant:
    """Answers one phrase: find the command, run it, put the outcome into words."""

    def __init__(
        self,
        matcher: IntentMatcher,
        commands: CommandRegistry,
        replies: Replies,
        detector: LanguageDetector | None = None,
    ) -> None:
        self._matcher = matcher
        self._commands = commands
        self._replies = replies
        self._detector = detector

    @property
    def languages(self) -> frozenset[str]:
        """Those it answers in: the ones with a language pack."""
        return self._replies.languages

    async def answer(self, text: str, *, actor: Actor, heard_in: str | None = None) -> Answer:
        """`heard_in`: the language STT heard, the turn's if the text's own is unclear."""
        among = self._replies.languages
        language = self._replies.pack_for(
            await language_of(text, heard_in=heard_in, detector=self._detector, among=among)
        )
        intent = await self._matcher.match(text)
        if intent is None:
            return Answer(self._replies.not_understood(language), language)
        outcome = await self._commands.invoke(intent.command, intent.args, TurnContext(actor))
        return Answer(self._replies.outcome(outcome, language), language)


async def language_of(
    text: str, *, heard_in: str | None, detector: LanguageDetector | None, among: frozenset[str]
) -> str | None:
    """The text's, else the one heard; None leaves the turn to the default.

    See docs/architecture/dialog.md#language-of-a-turn.
    """
    detected = None
    if detector is not None and len(among) > 1:
        try:
            detected = await detector.detect(text, among)
        except Exception:
            log.exception("language detection failed")
    return detected or heard_in
