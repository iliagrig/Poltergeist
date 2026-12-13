from datetime import UTC, datetime, timedelta, timezone
from importlib.resources import files
from pathlib import Path

import pytest

from poltergeist_hub.adapters.fluent_packs import FluentPacks
from poltergeist_hub.application.replies import HUB_MESSAGES, KINDS, Replies
from poltergeist_protocol import REPLY_KINDS, CurrentTime, Reply, Succeeded

PACKS = FluentPacks(files("poltergeist_hub") / "language")
VIENNA_WINTER = timezone(timedelta(hours=1))
SAMPLES: dict[type[Reply], Reply] = {
    CurrentTime: CurrentTime(time=datetime(2026, 12, 13, 13, 5, tzinfo=UTC)),
}


def test_polter_speaks_english_and_russian() -> None:
    assert PACKS.languages == {"en", "ru"}


@pytest.mark.parametrize("language", sorted(PACKS.languages))
def test_every_pack_has_every_message(language: str) -> None:
    assert PACKS.messages(language) == HUB_MESSAGES | KINDS.keys()


@pytest.mark.parametrize("language", sorted(PACKS.languages))
@pytest.mark.parametrize("kind", REPLY_KINDS)
def test_every_kind_renders_in_every_language(language: str, kind: type[Reply]) -> None:
    assert SAMPLES.keys() == set(REPLY_KINDS)
    replies = Replies(PACKS, default="en", zone=UTC)
    assert replies.outcome(Succeeded(result=SAMPLES[kind].model_dump(mode="json")), language)


@pytest.mark.parametrize(
    ("language", "said"), [("en", "It's 2:05\N{NARROW NO-BREAK SPACE}PM."), ("ru", "Сейчас 14:05.")]
)
def test_time_is_said_the_locales_way(language: str, said: str) -> None:
    time = datetime(2026, 12, 13, 14, 5, tzinfo=VIENNA_WINTER)
    assert PACKS.say(language, "current_time", {"time": time}) == said


def test_a_missing_value_is_an_error_not_a_guess() -> None:
    with pytest.raises(ExceptionGroup, match="current_time"):
        PACKS.say("en", "current_time", {})


def test_a_broken_pack_fails_at_load(tmp_path: Path) -> None:
    (tmp_path / "en.ftl").write_text("done = {\n")
    with pytest.raises(ValueError, match=r"en\.ftl"):
        FluentPacks(tmp_path)
