import logging
from collections.abc import AsyncIterable, AsyncIterator
from dataclasses import dataclass
from datetime import tzinfo
from typing import Protocol

from felix_hub.application.commands import CommandRegistry
from felix_hub.application.intents import IntentMatcher
from felix_hub.application.replies import Replies
from felix_protocol import Actor
from felix_sdk import Jobs, LanguageDetector

log = logging.getLogger(__name__)


class Scheduler(Protocol):
    def of(self, plugin: str, actor: Actor, language: str) -> Jobs:
        """A command call's jobs: its plugin's, from its actor's node, said in the turn's
        language."""
        ...


@dataclass(frozen=True)
class TurnContext:
    actor: Actor
    jobs: Jobs
    zone: tzinfo


class Answer:
    """What Felix says, as it's written: a pack's message comes in one piece.

    Read it once, `async for piece in answer`; `said` keeps what has been read.
    """

    def __init__(self, text: str | AsyncIterable[str], language: str) -> None:
        self.language = language
        """Of the pack the text comes from, so speech says it in that language."""
        self.said = ""
        self._pieces = _whole(text) if isinstance(text, str) else aiter(text)

    async def __aiter__(self) -> AsyncIterator[str]:
        async for piece in self._pieces:
            self.said += piece
            yield piece

    async def text(self) -> str:
        """All of it, once written."""
        async for _ in self:
            pass
        return self.said


async def _whole(text: str) -> AsyncIterator[str]:
    yield text


class Assistant:
    """Answers one phrase: find the command, run it, put the outcome into words."""

    def __init__(
        self,
        matcher: IntentMatcher,
        commands: CommandRegistry,
        replies: Replies,
        jobs: Scheduler,
        detector: LanguageDetector | None = None,
    ) -> None:
        self._matcher = matcher
        self._commands = commands
        self._replies = replies
        self._jobs = jobs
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
        intent = await self._matcher.match(text, language)
        if intent is None:
            return Answer(self._replies.not_understood(language), language)
        plugin, _, _ = intent.command.partition(".")
        jobs = self._jobs.of(plugin, actor, language)
        context = TurnContext(actor, jobs, self._replies.zone)
        outcome = await self._commands.invoke(intent.command, intent.args, context)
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
