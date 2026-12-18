import logging
from collections.abc import Mapping
from datetime import UTC, date, datetime, time, timedelta, tzinfo
from decimal import Decimal
from typing import Protocol
from zoneinfo import ZoneInfo

from pydantic import JsonValue, ValidationError

from felix_protocol import REPLY_KINDS, Failed, Outcome, Reply, Succeeded

log = logging.getLogger(__name__)

DONE = "done"
NOT_UNDERSTOOD = "not_understood"
FAILED = "failed"
SAID_ELSEWHERE = "said_elsewhere"
HUB_MESSAGES = frozenset({DONE, NOT_UNDERSTOOD, FAILED, SAID_ELSEWHERE})

KINDS: Mapping[str, type[Reply]] = {
    reply.model_fields["kind"].default: reply for reply in REPLY_KINDS
}

type Arg = (
    str
    | int
    | float
    | Decimal
    | datetime
    | date
    | time
    | timedelta
    | ZoneInfo
    | list[Arg]
    | dict[str, Arg]
)


class LanguagePacks(Protocol):
    """Messages per language: one for every reply kind and hub message."""

    @property
    def languages(self) -> frozenset[str]: ...

    def say(self, language: str, message: str, args: Mapping[str, Arg]) -> str: ...


class Replies:
    """Puts outcomes into words in the turn's language. See docs/architecture/dialog.md.

    A language without a pack, or none, falls back to the default.
    `zone=None` means the system's zone at the moment of the reply, so DST is right.
    """

    def __init__(self, packs: LanguagePacks, *, default: str, zone: tzinfo | None) -> None:
        if default not in packs.languages:
            raise ValueError(f"no language pack for the default language {default!r}")
        self._packs = packs
        self._default = default
        self._zone = zone

    @property
    def languages(self) -> frozenset[str]:
        """Those with a pack."""
        return self._packs.languages

    @property
    def zone(self) -> tzinfo:
        """The home's, now."""
        return self._zone or datetime.now().astimezone().tzinfo or UTC

    def pack_for(self, language: str | None) -> str:
        """The language a turn in `language` is answered in: its own if it has a pack."""
        return language if language in self._packs.languages else self._default

    def not_understood(self, language: str | None) -> str:
        return self._say(language, NOT_UNDERSTOOD)

    def failed(self, language: str | None) -> str:
        return self._say(language, FAILED)

    def said_elsewhere(self, node: str, language: str | None) -> str:
        """Why a job is said on a node other than `node`, its own."""
        return self._say(language, SAID_ELSEWHERE, {"node": node})

    def outcome(self, outcome: Outcome, language: str | None) -> str:
        match outcome:
            case Succeeded(result=result):
                try:
                    reply = reply_kind(result)
                except ValidationError:
                    log.exception("a result claims a reply kind it doesn't match")
                    return self._say(language, FAILED)
                if reply is None:
                    return self._say(language, DONE)
                return self._say(language, reply.kind, reply.model_dump(exclude={"kind"}))
            case Failed():
                return self._say(language, FAILED)

    def _say(
        self, language: str | None, message: str, fields: Mapping[str, object] | None = None
    ) -> str:
        fields = fields or {}
        zone = fields.get("zone")
        here = zone if isinstance(zone, ZoneInfo) else self._zone
        args = {name: self._arg(value, here) for name, value in fields.items()}
        return self._packs.say(self.pack_for(language), message, args)

    def _arg(self, value: object, zone: tzinfo | None) -> Arg:
        """Instants in `zone`: the kind's, else the home's."""
        match value:
            case datetime():
                return value.astimezone(zone)
            case bool():  # for a pack to select on
                return "true" if value else "false"
            case None:  # for a pack to select on: no zone means home
                return "none"
            case str() | int() | float() | Decimal() | date() | time() | timedelta() | ZoneInfo():
                return value
            case list() | tuple() | frozenset():  # durations, weekdays, alarms
                return [self._arg(item, zone) for item in value]
            case dict():
                return {str(name): self._arg(item, zone) for name, item in value.items()}
            case _:
                raise TypeError(f"a message can't say a {type(value).__name__}")


def reply_kind(result: JsonValue) -> Reply | None:
    """The kind `result` claims; None if it claims none. ValidationError if it breaks it."""
    if not isinstance(result, dict) or not isinstance(kind := result.get("kind"), str):
        return None
    reply = KINDS.get(kind)
    return None if reply is None else reply.model_validate(result)
