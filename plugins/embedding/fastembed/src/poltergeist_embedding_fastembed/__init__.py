"""Embeddings on the CPU with fastembed and ONNX Runtime. See docs/architecture/intents.md."""

import asyncio
import os
from collections.abc import Sequence
from pathlib import Path

from fastembed import TextEmbedding
from fastembed.common.model_description import ModelSource, PoolingType
from huggingface_hub import snapshot_download
from huggingface_hub.errors import LocalEntryNotFoundError
from pydantic import BaseModel, Field

from poltergeist_sdk import Embedder, Plugin

# paraphrase-multilingual-mpnet-base-v2, int8. Pinned: a model changed upstream
# would silently move every similarity the thresholds were set for.
REPO = "Xenova/paraphrase-multilingual-mpnet-base-v2"
REVISION = "e5d116277351513fd260955ece953ecddde7046e"
MODEL_FILE = "onnx/model_quantized.onnx"
FILES = [
    MODEL_FILE,
    "config.json",
    "special_tokens_map.json",
    "tokenizer.json",
    "tokenizer_config.json",
]
MODEL = "poltergeist/paraphrase-multilingual-mpnet-base-v2-int8"

TextEmbedding.add_custom_model(
    model=MODEL,
    pooling=PoolingType.MEAN,
    normalization=True,
    sources=ModelSource(hf=REPO),
    dim=768,
    model_file=MODEL_FILE,
)


class FastEmbedConfig(BaseModel):
    # The defaults are set by evals/intents: just above the closest phrase that must run no command.
    threshold: float = Field(
        default=0.77, gt=0, le=1, description="Least similarity to act on; higher: fewer mistakes"
    )
    margin: float = Field(
        default=0.02, ge=0, lt=1, description="Least lead of the best command over the next"
    )


plugin = Plugin("fastembed", config=FastEmbedConfig)


class FastEmbedder:
    def __init__(self, cache: Path, config: FastEmbedConfig) -> None:
        self.threshold = config.threshold
        self.margin = config.margin
        # cache_dir too: without it, fastembed makes one in /tmp, which a read-only container lacks.
        path = str(_download(cache))
        self._model = TextEmbedding(MODEL, specific_model_path=path, cache_dir=str(cache))

    async def embed(self, texts: Sequence[str]) -> list[list[float]]:
        # ONNX Runtime holds the CPU; the event loop keeps serving meanwhile.
        return await asyncio.to_thread(self._embed, list(texts))

    def _embed(self, texts: list[str]) -> list[list[float]]:
        return [[float(x) for x in vector] for vector in self._model.embed(texts)]


def cache_dir() -> Path:
    return Path(os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache") / "poltergeist"


def _download(cache: Path) -> Path:
    def fetch(*, offline: bool) -> str:
        return snapshot_download(
            REPO, revision=REVISION, allow_patterns=FILES, cache_dir=cache, local_files_only=offline
        )

    try:
        return Path(fetch(offline=True))
    except LocalEntryNotFoundError:
        return Path(fetch(offline=False))


@plugin.provider
def embedder(config: FastEmbedConfig) -> Embedder:
    return FastEmbedder(cache_dir(), config)
