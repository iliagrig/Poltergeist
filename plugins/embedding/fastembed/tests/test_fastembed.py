import asyncio
import tempfile
from collections.abc import Sequence

import pytest

from poltergeist_embedding_fastembed import FastEmbedConfig, FastEmbedder, cache_dir, embedder
from poltergeist_sdk import Embedder


@pytest.fixture(scope="module")
def model() -> Embedder:
    return embedder(FastEmbedConfig())


def similarity(a: Sequence[float], b: Sequence[float]) -> float:
    return sum(x * y for x, y in zip(a, b, strict=True))


def test_the_provider_fits_the_port(model: Embedder) -> None:
    assert isinstance(model, FastEmbedder)
    assert isinstance(model, Embedder)


def test_the_model_loads_without_a_temporary_directory(monkeypatch: pytest.MonkeyPatch) -> None:
    """A read-only container has none."""

    def none() -> str:
        raise FileNotFoundError("no usable temporary directory")

    monkeypatch.setattr(tempfile, "gettempdir", none)
    FastEmbedder(cache_dir(), FastEmbedConfig())


def test_meaning_crosses_languages(model: Embedder) -> None:
    time, russian, sandwich = asyncio.run(
        model.embed(["what time is it", "который час", "make me a sandwich"])
    )
    assert similarity(time, russian) > model.threshold > similarity(time, sandwich)


def test_vectors_have_unit_length(model: Embedder) -> None:
    [vector] = asyncio.run(model.embed(["what time is it"]))
    assert similarity(vector, vector) == pytest.approx(1, abs=1e-5)


def test_config_sets_how_sure_a_match_must_be() -> None:
    model = embedder(FastEmbedConfig(threshold=0.9, margin=0.1))
    assert (model.threshold, model.margin) == (0.9, 0.1)
