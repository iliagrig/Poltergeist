from dataclasses import dataclass

from poltergeist_hub.application.commands import CommandRegistry
from poltergeist_hub.application.intents import IntentMatcher
from poltergeist_hub.application.replies import Replies
from poltergeist_protocol import Actor, Failed, Succeeded

NOT_UNDERSTOOD = "hub.not_understood"
DONE = "hub.done"
FAILED = "hub.failed"


@dataclass(frozen=True)
class TurnContext:
    actor: Actor


class Assistant:
    """Answers one phrase: find the command, run it, put the outcome into words."""

    def __init__(self, matcher: IntentMatcher, commands: CommandRegistry, replies: Replies) -> None:
        self._matcher = matcher
        self._commands = commands
        self._replies = replies

    async def answer(self, text: str, actor: Actor) -> str:
        intent = await self._matcher.match(text)
        if intent is None:
            return self._replies.render(NOT_UNDERSTOOD)
        match await self._commands.invoke(intent.command, intent.args, TurnContext(actor)):
            case Succeeded(result=result):
                key = intent.command if intent.command in self._replies else DONE
                return self._replies.render(key, result)
            case Failed(message=message):
                return self._replies.render(FAILED, {"message": message})
