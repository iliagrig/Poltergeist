"""Plugin settings come from the config file, secrets from the environment.

See docs/architecture/config.md.
"""

import re
from typing import Any

from pydantic import Field
from pydantic.fields import FieldInfo

_ENV = "env"


def secret(env: str) -> Any:
    """A setting read only from the environment variable `env`, never from the config file."""
    if not re.fullmatch(r"[A-Z_][A-Z0-9_]*", env):
        raise ValueError(f"{env!r} must be an environment variable name like OPENAI_API_KEY")
    return Field(json_schema_extra={_ENV: env})


def secret_env(field: FieldInfo) -> str | None:
    """The environment variable a `secret()` setting reads; None for a plain setting."""
    extra = field.json_schema_extra
    env = extra.get(_ENV) if isinstance(extra, dict) else None
    return env if isinstance(env, str) else None
