"""The config as a TOML file; secrets from the environment and `.env`.

See docs/architecture/config.md.
"""

import os
import tomllib
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from dotenv import dotenv_values

from poltergeist_hub.application.config import ConfigError


def default_path() -> Path:
    home = os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config"
    return Path(home) / "poltergeist" / "config.toml"


def shown(path: Path) -> str:
    """The path as a user would type it."""
    return str(path).replace(str(Path.home()), "~", 1)


def read_file(path: Path | None) -> dict[str, Any]:
    """The file at `path`, or at the default path if it exists; no file means defaults."""
    if path is None:
        path = default_path()
        if not path.exists():
            return {}
    try:
        return tomllib.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        raise ConfigError(["no such file"], shown(path)) from None
    except tomllib.TOMLDecodeError as error:
        raise ConfigError([str(error)], shown(path)) from None


def read_env(directory: Path) -> Mapping[str, str]:
    """`.env` in `directory`, overridden by the real environment."""
    dotenv = {key: value for key, value in dotenv_values(directory / ".env").items() if value}
    return dotenv | os.environ
