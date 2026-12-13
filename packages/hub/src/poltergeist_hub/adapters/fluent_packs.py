from collections.abc import Mapping
from importlib.resources.abc import Traversable

from fluent.runtime import FluentBundle, FluentResource
from fluent.syntax import ast

from poltergeist_hub.application.replies import Arg


class FluentPacks:
    """Language packs in [Fluent](https://projectfluent.org): one `<language>.ftl` each."""

    def __init__(self, directory: Traversable) -> None:
        self._bundles: dict[str, FluentBundle] = {}
        self._messages: dict[str, frozenset[str]] = {}
        for file in directory.iterdir():
            if not file.name.endswith(".ftl"):
                continue
            language = file.name.removesuffix(".ftl")
            resource = FluentResource(file.read_text(encoding="utf-8"))
            if junk := [entry for entry in resource.body if isinstance(entry, ast.Junk)]:
                raise ValueError(f"{file.name}: {junk[0].annotations[0].message}")
            # Isolation marks keep mixed-direction text apart on screens; speech would read them.
            bundle = FluentBundle([language], use_isolating=False)
            bundle.add_resource(resource)
            self._bundles[language] = bundle
            self._messages[language] = frozenset(
                entry.id.name for entry in resource.body if isinstance(entry, ast.Message)
            )

    @property
    def languages(self) -> frozenset[str]:
        return frozenset(self._bundles)

    def messages(self, language: str) -> frozenset[str]:
        return self._messages[language]

    def say(self, language: str, message: str, args: Mapping[str, Arg]) -> str:
        bundle = self._bundles[language]
        pattern = bundle.get_message(message).value
        if pattern is None:
            raise LookupError(f"{language}.ftl: {message} has no value")
        text, errors = bundle.format_pattern(pattern, dict(args))
        if errors:
            raise ExceptionGroup(f"{language}.ftl: can't say {message}", errors)
        return str(text)
