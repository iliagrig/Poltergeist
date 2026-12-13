import asyncio
from collections.abc import Sequence

import pytest
from pydantic import BaseModel, SecretStr, ValidationError

from poltergeist_sdk import Embedder, Plugin, secret
from poltergeist_sdk.settings import secret_env
from poltergeist_sdk.testing import FakeContext


class Letters:
    def __init__(self, threshold: float) -> None:
        self.threshold = threshold
        self.margin = 0.05

    async def embed(self, texts: Sequence[str]) -> list[list[float]]:
        return [[float(len(text))] for text in texts]


class LettersConfig(BaseModel):
    threshold: float = 0.8
    api_key: SecretStr = secret("LETTERS_API_KEY")


class Shout(BaseModel):
    text: str


class Echo(BaseModel):
    text: str


def letters() -> Plugin:
    plugin = Plugin("letters", config=LettersConfig)

    @plugin.command()
    async def shout(args: Shout, config: LettersConfig) -> Echo:
        return Echo(text=f"{args.text.upper()} at {config.threshold}")

    @plugin.provider
    def embedder(config: LettersConfig) -> Embedder:
        return Letters(config.threshold)

    return plugin


SETTINGS = LettersConfig(threshold=0.5, api_key=SecretStr("sk-test-123"))


def test_a_command_gets_its_plugins_settings_by_type() -> None:
    command = letters().commands["letters.shout"].configured(SETTINGS)
    result = asyncio.run(command.run(FakeContext(), {"text": "hi"}))
    assert result == {"text": "HI at 0.5"}


def test_a_command_never_runs_without_its_settings() -> None:
    with pytest.raises(RuntimeError, match="without its plugin's settings"):
        asyncio.run(letters().commands["letters.shout"].run(FakeContext(), {"text": "hi"}))


def test_a_provider_gets_its_plugins_settings_by_type() -> None:
    embedder = letters().providers[Embedder].create(SETTINGS)
    assert isinstance(embedder, Letters)
    assert embedder.threshold == 0.5


def test_a_secret_names_its_variable_and_is_required() -> None:
    assert secret_env(LettersConfig.model_fields["api_key"]) == "LETTERS_API_KEY"
    assert secret_env(LettersConfig.model_fields["threshold"]) is None
    with pytest.raises(ValidationError):
        LettersConfig()


def test_a_secret_hides_its_value() -> None:
    assert "sk-test-123" not in repr(SETTINGS)


def test_a_secret_must_name_an_environment_variable() -> None:
    with pytest.raises(ValueError, match="environment variable name"):
        secret("openai key")


def test_settings_of_another_type_are_not_the_plugins() -> None:
    plugin = Plugin("letters", config=LettersConfig)

    def other(config: Shout) -> Embedder:  # noqa: ARG001 - the point of the test
        return Letters(0.5)

    with pytest.raises(TypeError, match="must be the plugin's config"):
        plugin.provider(other)
