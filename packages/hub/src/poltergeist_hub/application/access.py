"""Who may connect: every node shows a token. See docs/architecture/node.md#joining."""

import hmac
import secrets
from dataclasses import dataclass
from typing import Final

TOKEN_BYTES: Final = 32


@dataclass(frozen=True)
class OnThisMachine:
    """Showed the local token, which only the hub's user can read: may take any name."""


type Admission = OnThisMachine


class Access:
    def __init__(self) -> None:
        self.local_token = secrets.token_urlsafe(TOKEN_BYTES)
        """New at each start: the hub writes it where nodes on its machine read it."""

    def admit(self, token: str | None) -> Admission | None:
        """Whom the token admits; None turns the node away."""
        if token is not None and hmac.compare_digest(token.encode(), self.local_token.encode()):
            return OnThisMachine()
        return None
