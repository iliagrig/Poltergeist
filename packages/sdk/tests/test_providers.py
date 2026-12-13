from collections.abc import Collection, Sequence

import pytest

from poltergeist_sdk import Embedder, LanguageDetector, Plugin


class Letters:
    threshold = 0.8
    margin = 0.05

    async def embed(self, texts: Sequence[str]) -> list[list[float]]:
        return [[float(len(text))] for text in texts]


def letters() -> Embedder:
    return Letters()


def test_provider_is_registered_for_its_return_annotation() -> None:
    plugin = Plugin("letters")
    created = []

    @plugin.provider
    def embedder() -> Embedder:
        created.append(True)
        return Letters()

    assert plugin.providers[Embedder].factory is embedder
    assert not created, "the hub creates a provider only if it picks it"
    assert isinstance(plugin.providers[Embedder].create(None), Letters)


class Scripts:
    async def detect(self, text: str, among: Collection[str]) -> str | None:
        language = "ru" if any("а" <= char <= "я" for char in text) else "en"  # noqa: RUF001 - Cyrillic
        return language if language in among else None


def test_a_plugin_provides_each_port_it_returns() -> None:
    plugin = Plugin("both")
    plugin.provider(letters)

    @plugin.provider
    def detector() -> LanguageDetector:
        return Scripts()

    assert plugin.providers.keys() == {Embedder, LanguageDetector}


def test_the_hub_can_check_a_provider_against_its_port() -> None:
    assert isinstance(Letters(), Embedder)
    assert isinstance(Scripts(), LanguageDetector)
    assert not isinstance(Letters(), LanguageDetector)


def no_annotation():  # type: ignore[no-untyped-def]
    return Letters()


def not_a_port() -> Letters:
    return Letters()


def takes_args(model: str) -> Embedder:  # noqa: ARG001 - the point of the test
    return Letters()


@pytest.mark.parametrize("factory", [no_annotation, not_a_port, takes_args])
def test_bad_factories_fail_at_registration(factory: object) -> None:
    with pytest.raises(TypeError):
        Plugin("bad").provider(factory)  # type: ignore[type-var]


def test_a_plugin_provides_a_port_once() -> None:
    plugin = Plugin("letters")
    plugin.provider(letters)
    with pytest.raises(ValueError, match="already provides Embedder"):
        plugin.provider(letters)
