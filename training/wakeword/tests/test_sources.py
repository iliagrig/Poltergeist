from pathlib import Path

import pytest

from felix_training_wakeword.sources import Source, UnknownSourceError, download, manifest, source


def test_every_source_names_its_license_and_use() -> None:
    for src in manifest().values():
        assert src.license
        assert src.url.startswith("https://")
        assert src.use


def test_downloads_are_pinned() -> None:
    for src in manifest().values():
        if src.url.startswith("https://huggingface.co/"):
            assert src.revision
        elif src.url.endswith((".pt", ".onnx", ".tar.gz", ".tgz")):
            assert src.sha256


def test_a_source_missing_from_the_manifest_fails() -> None:
    with pytest.raises(UnknownSourceError, match=r"sources\.toml"):
        source("youtube")


def test_a_download_that_doesnt_match_its_hash_is_dropped(tmp_path: Path) -> None:
    served = tmp_path / "served.bin"
    served.write_bytes(b"not the model")
    src = Source("model", "a model", "MIT", served.as_uri(), "tests", sha256="0" * 64)
    to = tmp_path / "cache" / "model.bin"

    with pytest.raises(ValueError, match="sha256"):
        download(src, to)

    assert not to.exists()
    assert not list(to.parent.iterdir())
