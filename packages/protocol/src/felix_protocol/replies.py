"""Reply kinds: results the hub can say in every language. See docs/adr/0013."""

from typing import Final, Literal

from pydantic import AwareDatetime, BaseModel


class Reply(BaseModel, frozen=True):
    """A result the hub can say in every language.

    Subclass a kind to add fields for other callers; the hub says only the kind's own fields.
    """

    kind: str


class CurrentTime(Reply, frozen=True):
    """The time now."""

    kind: Literal["current_time"] = "current_time"
    time: AwareDatetime


REPLY_KINDS: Final[tuple[type[Reply], ...]] = (CurrentTime,)
