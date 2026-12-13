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

    async def answer(self, text: str, *, actor: Actor, language: str | None = None) -> Answer:
        """`language` is the input's, such as STT's; without it, the text's is detected."""
        language = self._replies.pack_for(language or await self._detect(text))
        intent = await self._matcher.match(text)
        if intent is None:
            return Answer(self._replies.not_understood(language), language)
        outcome = await self._commands.invoke(intent.command, intent.args, TurnContext(actor))
        return Answer(self._replies.outcome(outcome, language), language)

    async def _detect(self, text: str) -> str | None:
        """None leaves the turn to the replies' default language."""
        among = self._replies.languages
        if self._detector is None or len(among) <= 1:
            return None
        try:
            return await self._detector.detect(text, among)
        except Exception:
            log.exception("language detection failed")
            return None
