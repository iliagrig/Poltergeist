"""The hub's settings: its own tables, then every plugin's. See docs/architecture/config.md."""

from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass
from datetime import tzinfo
from ipaddress import ip_address
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import BaseModel, Field, ValidationInfo, field_validator

from poltergeist_runtime import config
from poltergeist_sdk import Plugin


class HubConfig(BaseModel, extra="forbid", frozen=True):
    language: str = Field(
        default="en",
        pattern=r"^[a-z]{2,3}$",
        description="The language of a turn whose language is unknown",
    )
    timezone: str | None = Field(
        default=None,
        description="Home time zone, an IANA name like Europe/Vienna; default: the system's",
    )

    @field_validator("language")
    @classmethod
    def _has_pack(cls, language: str, info: ValidationInfo) -> str:
        languages: Collection[str] | None = (info.context or {}).get("languages")
        if languages is not None and language not in languages:
            known = ", ".join(sorted(languages))
            raise ValueError(f"no language pack for {language!r}; there are {known}")
        return language

    @field_validator("timezone")
    @classmethod
    def _known(cls, timezone: str | None) -> str | None:
        if timezone is not None:
            try:
                ZoneInfo(timezone)
            except (ZoneInfoNotFoundError, ValueError) as error:
                raise ValueError(f"unknown time zone {timezone!r}") from error
        return timezone

    listen: str = Field(
        default="127.0.0.1:8765",
        description="host:port where nodes connect; loopback only until node tokens exist",
    )

    @field_validator("listen")
    @classmethod
    def _loopback(cls, listen: str) -> str:
        host, port = address(listen)
        if host != "localhost" and not _is_loopback(host):
            raise ValueError(
                f"{host} isn't loopback: until node tokens exist, a remote node"
                " reaches the hub through an SSH tunnel"
            )
        if not 0 < port < 2**16:
            raise ValueError(f"no port {port}")
        return listen

    @property
    def zone(self) -> tzinfo | None:
        """None means the system's zone, looked up when it's needed."""
        return ZoneInfo(self.timezone) if self.timezone else None


def address(listen: str) -> tuple[str, int]:
    """`host:port` or `[ipv6]:port` as host and port."""
    host, colon, port = listen.rpartition(":")
    if not colon or not host or not port.isdigit():
        raise ValueError(f"{listen!r} isn't host:port")
    return host.removeprefix("[").removesuffix("]"), int(port)


def _is_loopback(host: str) -> bool:
    try:
        return ip_address(host).is_loopback
    except ValueError:
        return False


class VoiceConfig(BaseModel, extra="forbid", frozen=True):
    pause: float = Field(
        default=0.5,
        gt=0,
        le=5,  # rejects milliseconds such as 500
        description="Seconds without speech that end a spoken phrase",
    )


class HubTables(BaseModel, extra="forbid", frozen=True):
    """The hub's own tables in its file; `[providers]` and `[plugins]` are every role's."""

    hub: HubConfig = Field(default_factory=HubConfig)
    voice: VoiceConfig = Field(default_factory=VoiceConfig)


@dataclass(frozen=True, kw_only=True)
class Config(config.Config):
    hub: HubConfig
    voice: VoiceConfig


def load(
    plugins: Sequence[Plugin],
    data: Mapping[str, Any],
    env: Mapping[str, str],
    *,
    languages: Collection[str],
) -> Config:
    """Checks the file's `data` against the schema; secrets come from `env`.

    `languages` are those the hub has a language pack for.
    """
    tables, loaded = config.load(
        plugins, data, env, role="hub", tables=HubTables, context={"languages": languages}
    )
    return Config(
        hub=tables.hub,
        voice=tables.voice,
        providers=loaded.providers,
        plugins=loaded.plugins,
        off=loaded.off,
    )


def json_schema(plugins: Sequence[Plugin]) -> dict[str, Any]:
    """The schema of the hub's file, for editors."""
    return config.json_schema(plugins, HubTables)
