"""The config as a TOML file; secrets from the environment and `.env`.

See docs/architecture/config.md.
"""

import os
import tomllib
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from dotenv import dotenv_values

from poltergeist_runtime.config import ConfigError


def default_path(name: str) -> Path:
    """Where a role's file `name`, such as `hub.toml`, is found without `--config`."""
    home = os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config"
    return Path(home) / "poltergeist" / name


def shown(path: Path) -> str:
    """The path as a user would type it."""
    return str(path).replace(str(Path.home()), "~", 1)


def read_file(path: Path | None, *, default: str) -> dict[str, Any]:
    """The file at `path`, or the `default` one if it exists; no file means defaults."""
    if path is None:
        path = default_path(default)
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
