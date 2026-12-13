import pytest

from poltergeist_hub import bootstrap
from poltergeist_sdk import Plugin


def test_polter_says_why_it_cant_start(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(bootstrap, "load_plugins", lambda _: [Plugin("clock")])
    assert bootstrap.main(["chat"]) == 1
    assert capsys.readouterr().err == (
        "polter: no embedder installed: install poltergeist-embedding-fastembed\n"
    )
