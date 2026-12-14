"""Who may connect: every node shows a token. See docs/architecture/node.md#joining."""

import hashlib
import hmac
import secrets
from collections.abc import Callable
from contextlib import AbstractContextManager
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Final, Protocol

TOKEN_BYTES: Final = 32
INVITE_FOR: Final = timedelta(minutes=10)
ALPHABET: Final = "0123456789ABCDEFGHJKMNPQRSTVWXYZ"
"""Crockford's base32: no I, L, O or U, so a code read aloud or retyped stays the same code."""
CODE_LENGTH: Final = 8
"""40 bits: unguessable within an invite's 10 minutes."""


@dataclass(frozen=True)
class JoinedNode:
    token_sha256: str
    joined: datetime


@dataclass
class Records:
    """What the hub keeps about who may connect."""

    nodes: dict[str, JoinedNode] = field(default_factory=dict)
    invites: dict[str, datetime] = field(default_factory=dict)
    """Each code's SHA-256, and when it expires."""


class AccessStore(Protocol):
    def read(self) -> Records: ...

    def change(self) -> AbstractContextManager[Records]:
        """The records to change in place, kept on exit; meanwhile, other writers wait."""
        ...


@dataclass(frozen=True)
class AsNode:
    """Showed the token it got by joining: may connect under that name only."""

    name: str


@dataclass(frozen=True)
class OnThisMachine:
    """Showed the local token, which only the hub's user can read: may take any name."""


@dataclass(frozen=True)
class Invited:
    """Showed a fresh invite's code: may join under any name."""

    code_sha256: str


type Admission = AsNode | OnThisMachine | Invited


class InviteGoneError(Exception):
    """The invite was used or expired after it admitted the node."""


class Access:
    def __init__(
        self, store: AccessStore, now: Callable[[], datetime] = lambda: datetime.now(UTC)
    ) -> None:
        self._store = store
        self._now = now
        self.local_token = secrets.token_urlsafe(TOKEN_BYTES)
        """New at each start: the hub writes it where nodes on its machine read it."""

    def admit(self, token: str | None) -> Admission | None:
        """Whom the token admits; None turns the node away."""
        if token is None:
            return None
        if hmac.compare_digest(token.encode(), self.local_token.encode()):
            return OnThisMachine()
        records = self._store.read()
        digest = _sha256(token)
        for name, node in records.nodes.items():
            if hmac.compare_digest(node.token_sha256, digest):
                return AsNode(name)
        code = _sha256(_normalized(token))
        expires = records.invites.get(code)
        return Invited(code) if expires and expires > self._now() else None

    def invite(self) -> str:
        """A code a node joins with, once, within `INVITE_FOR`: `7KQ2-M9XD`."""
        code = "".join(secrets.choice(ALPHABET) for _ in range(CODE_LENGTH))
        with self._store.change() as records:
            self._forget_expired(records)
            records.invites[_sha256(code)] = self._now() + INVITE_FOR
        return f"{code[:4]}-{code[4:]}"

    def join(self, invited: Invited, name: str) -> str:
        """Spends the invite on a new token for `name`; a name that joined before gets a new one."""
        token = secrets.token_urlsafe(TOKEN_BYTES)
        with self._store.change() as records:
            expires = records.invites.pop(invited.code_sha256, None)
            if expires is None or expires <= self._now():
                raise InviteGoneError("the invite was used or expired")
            records.nodes[name] = JoinedNode(_sha256(token), joined=self._now())
        return token

    def joined(self) -> dict[str, JoinedNode]:
        """The joined nodes, by name."""
        return dict(sorted(self._store.read().nodes.items()))

    def remove(self, name: str) -> bool:
        """Revokes the node's token; False if no node joined under `name`."""
        with self._store.change() as records:
            return records.nodes.pop(name, None) is not None

    def _forget_expired(self, records: Records) -> None:
        now = self._now()
        records.invites = {code: at for code, at in records.invites.items() if at > now}


def _sha256(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


def _normalized(code: str) -> str:
    """As `invite` made it, however it was typed: `7kq2 m9xd`, `7KQ2M9XD`."""
    typed = "".join(code.upper().split()).replace("-", "")
    return typed.translate(str.maketrans("OIL", "011"))
