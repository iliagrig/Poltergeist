"""The datasets and models the tool downloads, each with its license: `sources.toml`."""

import hashlib
import logging
import os
import tomllib
import urllib.request
from dataclasses import dataclass
from importlib.resources import files
from pathlib import Path

logger = logging.getLogger(__name__)

CACHE = Path(os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache") / "felix" / "wakeword"
HUGGING_FACE = "https://huggingface.co/"
DATASETS = HUGGING_FACE + "datasets/"


class UnknownSourceError(LookupError):
    pass


@dataclass(frozen=True)
class Source:
    name: str
    what: str
    license: str
    url: str
    use: str
    revision: str | None = None
    sha256: str | None = None

    @property
    def repo(self) -> str:
        """The Hugging Face dataset, for a source hosted there."""
        if not self.url.startswith(DATASETS):
            raise ValueError(f"{self.name} isn't a Hugging Face dataset: {self.url}")
        return self.url.removeprefix(DATASETS)

    @property
    def model(self) -> str:
        """The Hugging Face model, for a model hosted there."""
        if not self.url.startswith(HUGGING_FACE) or self.url.startswith(DATASETS):
            raise ValueError(f"{self.name} isn't a Hugging Face model: {self.url}")
        return self.url.removeprefix(HUGGING_FACE)


def manifest() -> dict[str, Source]:
    text = files(__package__).joinpath("sources.toml").read_text(encoding="utf-8")
    return {name: Source(name=name, **table) for name, table in tomllib.loads(text).items()}


def source(name: str) -> Source:
    found = manifest().get(name)
    if found is None:
        raise UnknownSourceError(f"{name} isn't in sources.toml: add it there with its license")
    return found


def download(src: Source, to: Path) -> Path:
    """`src.url` into `to`, once, checked against `src.sha256`."""
    if to.exists():
        return to
    to.parent.mkdir(parents=True, exist_ok=True)
    partial = to.with_suffix(to.suffix + ".partial")
    logger.info("downloading %s, once: %s", src.what, src.url)
    urllib.request.urlretrieve(src.url, partial)  # noqa: S310 - an https URL from sources.toml
    if src.sha256 and _sha256(partial) != src.sha256:
        partial.unlink()
        raise ValueError(f"{src.url} doesn't match the sha256 in sources.toml")
    partial.replace(to)
    return to


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as file:
        while chunk := file.read(1 << 24):
            digest.update(chunk)
    return digest.hexdigest()
