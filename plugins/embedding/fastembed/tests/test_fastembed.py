import asyncio
from collections.abc import Sequence

import pytest

from poltergeist_embedding_fastembed import FastEmbedder, embedder
from poltergeist_sdk import Embedder


@pytest.fixture(scope="module")
def model() -> Embedder:
    return embedder()


def similarity(a: Sequence[float], b: Sequence[float]) -> float:
    return sum(x * y for x, y in zip(a, b, strict=True))


def test_the_provider_fits_the_port(model: Embedder) -> None:
    assert isinstance(model, FastEmbedder)
    assert isinstance(model, Embedder)


def test_meaning_crosses_languages(model: Embedder) -> None:
    time, russian, sandwich = asyncio.run(
        model.embed(["what time is it", "который час", "make me a sandwich"])
    )
    assert similarity(time, russian) > model.threshold > similarity(time, sandwich)


def test_vectors_have_unit_length(model: Embedder) -> None:
    [vector] = asyncio.run(model.embed(["what time is it"]))
    assert similarity(vector, vector) == pytest.approx(1, abs=1e-5)
