import string
from collections.abc import Mapping, Sequence
from datetime import datetime, tzinfo
from typing import Any

from pydantic import JsonValue


class Replies:
    """Puts command results into words with per-command templates.

    Results are JSON, so a format spec says how to read a value: `{time:time}`
    reads an ISO 8601 timestamp and says it in the home time zone.
    `zone=None` means the system's zone at the moment of the reply, so DST is right.
    """

    def __init__(self, templates: Mapping[str, str], zone: tzinfo | None) -> None:
        self._templates = dict(templates)
        self._formatter = _Formatter(zone)

    def __contains__(self, key: object) -> bool:
        return key in self._templates

    def render(self, key: str, values: JsonValue = None) -> str:
        fields = values if isinstance(values, dict) else {}
        return self._formatter.format(self._templates[key], **fields)


class _Formatter(string.Formatter):
    def __init__(self, zone: tzinfo | None) -> None:
        self._zone = zone

    def get_field(
        self,
        field_name: str,
        args: Sequence[Any],  # noqa: ARG002 - fixed by string.Formatter
        kwargs: Mapping[str, Any],
    ) -> Any:
        # Templates name result fields only; attribute access like {x.__class__} stays out.
        if not field_name.isidentifier():
            raise ValueError(f"template field {field_name!r} must be a plain name")
        return kwargs[field_name], field_name

    def format_field(self, value: Any, format_spec: str) -> str:
        if format_spec == "time":
            # 24-hour for every language until replies get locale-aware formatting.
            return datetime.fromisoformat(value).astimezone(self._zone).strftime("%H:%M")
        return str(super().format_field(value, format_spec))
