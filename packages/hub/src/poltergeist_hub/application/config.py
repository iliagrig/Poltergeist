"""One schema from the hub's settings and every plugin's. See docs/architecture/config.md."""

import re
from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import tzinfo
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import BaseModel, ConfigDict, Field, ValidationError, create_model, field_validator
from pydantic.json_schema import models_json_schema

from poltergeist_sdk import Plugin
from poltergeist_sdk.providers import PORTS
from poltergeist_sdk.settings import secret_env

VERSION = 1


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

    @field_validator("timezone")
    @classmethod
    def _known(cls, timezone: str | None) -> str | None:
        if timezone is not None:
            try:
                ZoneInfo(timezone)
            except (ZoneInfoNotFoundError, ValueError) as error:
                raise ValueError(f"unknown time zone {timezone!r}") from error
        return timezone

    @property
    def zone(self) -> tzinfo | None:
        """None means the system's zone, looked up when it's needed."""
        return ZoneInfo(self.timezone) if self.timezone else None


class VoiceConfig(BaseModel, extra="forbid", frozen=True):
    pause: float = Field(
        default=0.5,
        gt=0,
        le=5,  # rejects milliseconds such as 500
        description="Seconds without speech that end a spoken phrase",
    )


@dataclass(frozen=True)
class Config:
    hub: HubConfig
    providers: Mapping[str, Sequence[str]]
    """Plugins in order of preference, per port: `embedder`."""
    plugins: Mapping[str, BaseModel | None]
    """Enabled plugins and their settings; None for a plugin without settings."""
    off: Mapping[str, str] = field(default_factory=dict)
    """Enabled plugins that can't run on this machine, and what to do: set a missing key."""
    voice: VoiceConfig = field(default_factory=VoiceConfig)


class ConfigError(Exception):
    """Every problem found, one per line, so a user fixes them in one go."""

    def __init__(self, problems: Sequence[str], source: str | None = None) -> None:
        self.problems = tuple(problems)
        prefix = f"{source}: " if source else ""
        super().__init__("\n".join(prefix + problem for problem in problems))


def port_key(port: type) -> str:
    """The port's key in `[providers]`: LanguageDetector → language_detector."""
    return re.sub(r"(?<!^)(?=[A-Z])", "_", port.__name__).lower()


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
    problems: list[str] = []
    data = dict(data)
    version = data.pop("version", VERSION)
    if version != VERSION:
        problems.append(f"version: this hub reads version {VERSION}, not {version!r}")
    hub = _validate(HubConfig, data.pop("hub", {}), "hub", problems)
    if hub and hub.language not in languages:
        known = ", ".join(sorted(languages))
        problems.append(f"hub.language: no language pack for {hub.language!r}; there are {known}")
    voice = _validate(VoiceConfig, data.pop("voice", {}), "voice", problems)
    tables = _table(data.pop("plugins", {}), "plugins", problems)
    installed = {plugin.name: plugin for plugin in plugins}
    problems += [f"plugins.{name}: no such plugin installed" for name in tables.keys() - installed]

    settings: dict[str, BaseModel | None] = {}
    off: dict[str, str] = {}
    for plugin in plugins:
        table = _table(tables.get(plugin.name, {}), f"plugins.{plugin.name}", problems)
        enabled = table.pop("enabled", True)
        if enabled is True:
            missing = _missing_keys(plugin, env)
            config = _settings(plugin, table, env, problems)
            if missing:
                off[plugin.name] = f"set {', '.join(missing)} in the environment or .env"
            else:
                settings[plugin.name] = config
        elif enabled is not False:
            problems.append(f"plugins.{plugin.name}.enabled: true or false")

    providers = _providers(
        _table(data.pop("providers", {}), "providers", problems),
        plugins,
        settings.keys() | off.keys(),
        problems,
    )
    problems += [f"{key}: unknown setting" for key in data]
    if problems or hub is None or voice is None:
        raise ConfigError(problems)
    return Config(hub, providers, settings, off, voice)


def json_schema(plugins: Sequence[Plugin]) -> dict[str, Any]:
    """The file's schema, for editors: secrets aren't in it, as they can't be in the file."""
    tables = {plugin.name: _file_model(plugin) for plugin in plugins}
    models: list[type[BaseModel]] = [HubConfig, VoiceConfig, *tables.values()]
    refs, defs = models_json_schema([(model, "validation") for model in models])
    ports = {
        port_key(port): {"type": "array", "items": {"enum": names}}
        for port in PORTS
        if (names := [plugin.name for plugin in plugins if port in plugin.providers])
    }
    plugin_tables = {name: refs[model, "validation"] for name, model in tables.items()}
    return {
        "$schema": "https://json-schema.org/draft/2020-12/schema",
        "title": "Poltergeist config",
        **_table_schema(
            {
                "version": {"const": VERSION, "default": VERSION},
                "hub": refs[HubConfig, "validation"],
                "voice": refs[VoiceConfig, "validation"],
                "providers": _table_schema(ports),
                "plugins": _table_schema(plugin_tables),
            }
        ),
        **defs,
    }


def _table_schema(properties: dict[str, Any]) -> dict[str, Any]:
    return {"type": "object", "properties": properties, "additionalProperties": False}


def _settings(
    plugin: Plugin, table: dict[str, Any], env: Mapping[str, str], problems: list[str]
) -> BaseModel | None:
    where = f"plugins.{plugin.name}"
    model = plugin.config_model
    fields = model.model_fields if model else {}
    problems += [f"{where}.{key}: unknown setting" for key in table if key not in fields]
    values = {key: value for key, value in table.items() if key in fields}
    missing: set[str] = set()
    for name, setting in fields.items():
        if (variable := secret_env(setting)) is None:
            continue
        if name in values:
            problems.append(f"{where}.{name}: secrets go in the environment or .env, as {variable}")
            del values[name]
        if variable in env:
            values[name] = env[variable]
        else:
            missing.add(name)
    if model is None:
        return None
    return _validate(model, values, where, problems, skip=missing)


def _missing_keys(plugin: Plugin, env: Mapping[str, str]) -> list[str]:
    """The environment variables of its secrets that aren't set."""
    fields = plugin.config_model.model_fields if plugin.config_model else {}
    variables = (secret_env(setting) for setting in fields.values())
    return [variable for variable in variables if variable is not None and variable not in env]


def _providers(
    table: dict[str, Any],
    plugins: Sequence[Plugin],
    enabled: Collection[str],
    problems: list[str],
) -> dict[str, tuple[str, ...]]:
    ports = {port_key(port): port for port in PORTS}
    order = {}
    for key, names in table.items():
        port = ports.get(key)
        if port is None:
            problems.append(f"providers.{key}: unknown port; known: {', '.join(ports)}")
        elif not (isinstance(names, list) and all(isinstance(name, str) for name in names)):
            problems.append(f"providers.{key}: a list of plugin names")
        else:
            offers = {p.name for p in plugins if p.name in enabled and port in p.providers}
            problems += [
                f"providers.{key}: {name} isn't an enabled plugin providing {port.__name__}"
                for name in names
                if name not in offers
            ]
            order[key] = tuple(names)
    return order


def _validate[M: BaseModel](
    model: type[M],
    values: object,
    where: str,
    problems: list[str],
    skip: Collection[str] = (),
) -> M | None:
    try:
        return model.model_validate(values)
    except ValidationError as error:
        for problem in error.errors():
            if problem["loc"] and problem["loc"][0] in skip:
                continue
            path = ".".join(str(part) for part in (where, *problem["loc"]))
            problems.append(f"{path}: {_reason(problem['type'], problem['msg'])}")
        return None


def _reason(kind: str, message: str) -> str:
    if kind == "value_error":
        message = message.removeprefix("Value error, ")
    return {"missing": "required", "extra_forbidden": "unknown setting"}.get(
        kind, message[:1].lower() + message[1:]
    )


def _table(value: object, where: str, problems: list[str]) -> dict[str, Any]:
    if isinstance(value, dict):
        return dict(value)
    problems.append(f"{where}: a table")
    return {}


def _file_model(plugin: Plugin) -> type[BaseModel]:
    """A plugin's table as the file holds it: its settings without secrets, plus `enabled`."""
    model = plugin.config_model
    fields: dict[str, Any] = {
        name: (setting.annotation, setting)
        for name, setting in (model.model_fields.items() if model else ())
        if secret_env(setting) is None
    }
    enabled = Field(default=True, description="false turns the plugin off")
    return create_model(
        f"{plugin.name}_settings",
        __config__=ConfigDict(extra="forbid"),
        enabled=(bool, enabled),
        **fields,
    )
