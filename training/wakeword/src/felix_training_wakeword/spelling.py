# ruff: noqa: RUF001 - a table of Cyrillic letters
"""Spellings to bake a word for: the phrase encoder reads any text, but each rates differently."""

import itertools

STRESS = "+"
LATIN: dict[str, tuple[str, ...]] = {
    "а": ("a",), "б": ("b",), "в": ("v",), "г": ("g",), "д": ("d",), "е": ("e",),
    "ё": ("yo",), "ж": ("zh",), "з": ("z",), "и": ("i",), "й": ("y",), "к": ("k",),
    "л": ("l",), "м": ("m",), "н": ("n",), "о": ("o",), "п": ("p",), "р": ("r",),
    "с": ("s",), "т": ("t",), "у": ("u",), "ф": ("f", "ph"), "х": ("kh", "h"), "ц": ("ts",),
    "ч": ("ch",), "ш": ("sh",), "щ": ("shch",), "ъ": ("",), "ы": ("y",), "ь": ("",),
    "э": ("e", "eh", "eu"), "ю": ("yu",), "я": ("ya",),
    "кс": ("ks", "x"),
}  # fmt: skip
"""Each letter's ways into Latin, the plainest first: «Феликс» rates 88% as feliks, 3% as phelix."""
MOST = 8
"""Spellings tried per word: each costs a pass over the calibration audio."""


def bare(word: str) -> str:
    """`word` without stress marks, as people write it."""
    return word.replace(STRESS, "")


def latin(word: str) -> list[str]:
    """`word`'s transliterations, the plainest first: «Феликс» → feliks, felix, pheliks, …"""
    parts: list[tuple[str, ...]] = []
    text = bare(word).lower()
    i = 0
    while i < len(text):
        pair = text[i : i + 2]
        if pair in LATIN:
            parts.append(LATIN[pair])
            i += 2
            continue
        parts.append(LATIN.get(text[i], (text[i],)))
        i += 1
    spellings = ("".join(p) for p in itertools.product(*parts))
    return list(dict.fromkeys(spellings))[:MOST]


def candidates(word: str) -> list[str]:
    """What to bake `word` for: as written, then its transliterations."""
    written = bare(word).lower()
    return list(dict.fromkeys([written, *latin(word)]))[:MOST]
