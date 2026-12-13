from dataclasses import dataclass

from poltergeist_hub.application.commands import CommandRegistry
from poltergeist_hub.application.intents import IntentMatcher
from poltergeist_hub.application.replies import Replies
from poltergeist_protocol import Actor


@dataclass(frozen=True)
class TurnContext:
    actor: Actor


class Assistant:
    """Answers one phrase: find the command, run it, put the outcome into words."""

    def __init__(self, matcher: IntentMatcher, commands: CommandRegistry, replies: Replies) -> None:
        self._matcher = matcher
        self._commands = commands
        self._replies = replies

    async def answer(self, text: str, *, language: str, actor: Actor) -> str:
        intent = await self._matcher.match(text)
        if intent is None:
            return self._replies.not_understood(language)
        outcome = await self._commands.invoke(intent.command, intent.args, TurnContext(actor))
        return self._replies.outcome(outcome, language)
