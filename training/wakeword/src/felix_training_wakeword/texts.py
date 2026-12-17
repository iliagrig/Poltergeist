# ruff: noqa: RUF001 - Russian texts
"""What the voices say: a word alone and run into commands, its confusables, commands alone."""

import hashlib
import tomllib
from collections.abc import Iterator
from dataclasses import dataclass
from importlib.resources import files
from itertools import cycle
from pathlib import Path
from typing import Literal

import numpy as np

from .spelling import bare

Kind = Literal["positive", "confusable", "speech"]

FORMS = (
    ("{w}!", 3),
    ("{w}.", 1),
    ("{w}, {c}.", 4),
    ("{w}, {c}?", 1),
    ("{w} {c}", 4),
    ("ну, {w}, {c}", 1),
    ("слушай, {w}, {c}.", 1),
    ("эй, {w}! {c}", 1),
    ("а {w}, {c}?", 1),
)
"""Templates and their weights: a comma makes TTS pause, so a third run the command straight in."""
CONFUSABLES = {
    "феликс": (
        "Феникс", "Алекс", "Алексей", "Филипп", "Фелиция", "рефлекс", "эффект", "фикус",
        "пеликан", "реликт", "Макс", "Рекс", "сфинкс", "комплекс", "кодекс", "индекс",
    ),
}  # fmt: skip
"""Close to the word, by ear. Not «Феликса» or «Феликсу»: they name it too."""
INTENTS = Path(__file__).parents[4] / "evals" / "intents"
"""The phrases the assistant is tested on, when the tool runs from the repo."""
HELD_OUT = 5
"""One command in this many is kept for evals, so evals hear commands training never did."""


@dataclass(frozen=True)
class Line:
    kind: Kind
    text: str
    """As a TTS reads it: `+` marks stress, for Silero."""
    phrase: str
    """The word or confusable the line must be heard saying; empty for a command alone."""
    language: str
    """Of what follows the word: `ru` or `en`."""


def commands() -> dict[str, tuple[str, ...]]:
    """Commands by language: everyday ones, and the intent evals' when the repo is here."""
    found: dict[str, list[str]] = {}
    text = files(__package__).joinpath("commands.toml").read_text(encoding="utf-8")
    for language, phrases in tomllib.loads(text).items():
        found.setdefault(language, []).extend(phrases)
    for path in sorted(INTENTS.glob("*.toml")):
        for phrases in tomllib.loads(path.read_text(encoding="utf-8")).values():
            found.setdefault(path.stem, []).extend(phrases)
    return {language: tuple(dict.fromkeys(phrases)) for language, phrases in found.items()}


def held_out(command: str) -> bool:
    return int(hashlib.sha256(command.encode()).hexdigest(), 16) % HELD_OUT == 0


def pool(evals: bool, english: bool = True) -> list[tuple[str, str]]:
    """(language, command): for `evals` only those training doesn't hear; Silero can't do `en`."""
    return [
        (language, c)
        for language, phrases in commands().items()
        if english or language == "ru"
        for c in phrases
        if held_out(c) == evals
    ]


def lines(
    kind: Kind, names: tuple[str, ...], n: int, after: list[tuple[str, str]], seed: int
) -> list[Line]:
    """`n` lines of `kind`, each saying one of `names` (none for speech) before a command."""
    rng = np.random.default_rng(seed)
    forms, weights = zip(*FORMS, strict=True)
    p = np.array(weights) / sum(weights)
    out = []
    for name in _cycled(names or ("",), n, rng):
        language, command = after[rng.integers(len(after))]
        if kind == "speech":
            out.append(Line(kind, _capital(command), "", language))
            continue
        form = forms[rng.choice(len(forms), p=p)]
        out.append(Line(kind, _capital(form.format(w=name, c=command)), bare(name), language))
    return out


def _cycled(names: tuple[str, ...], n: int, rng: np.random.Generator) -> Iterator[str]:
    order = list(names)
    rng.shuffle(order)
    for _, name in zip(range(n), cycle(order), strict=False):
        yield name


def _capital(text: str) -> str:
    return text[0].upper() + text[1:]
