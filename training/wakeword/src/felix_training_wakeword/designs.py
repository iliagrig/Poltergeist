"""Voices designed from descriptions: Qwen3-TTS and VoxCPM2 make a voice from each."""

import numpy as np

WHO = (
    "A boy of about ten", "A girl of about ten", "A teenage boy", "A teenage girl",
    "A young man in his twenties", "A young woman in her twenties",
    "A man in his thirties", "A woman in her thirties", "A man in his forties",
    "A woman in her forties", "A man in his fifties", "A woman in her fifties",
    "A man in his sixties", "A woman in her sixties",
    "An elderly man in his seventies", "An elderly woman in her seventies",
)  # fmt: skip
TIMBRE = (
    "deep", "low", "warm", "bright", "high-pitched", "husky", "breathy", "nasal", "raspy",
    "thin", "resonant", "soft", "hoarse", "clear", "gravelly", "velvety",
)  # fmt: skip
MANNER = (
    "calm", "cheerful", "tired", "sleepy", "irritated", "bored", "excited", "matter-of-fact",
    "a bit shy", "confident", "with a stuffy nose", "half-whispering",
    "loud, as if calling from another room", "mumbling", "distracted", "friendly", "hurried",
)  # fmt: skip
PACE = ("slowly", "at a relaxed pace", "at a normal pace", "quickly", "very fast")
ACCENT = (
    "", "", "", "", "", "", "", "",
    " with a slight Ukrainian accent", " with a Caucasian accent", " with a Central Asian accent",
    " with an English accent", " with a German accent", " with a slight Belarusian accent",
)  # fmt: skip
"""Mostly native speakers."""


def designs(n: int, seed: int, avoid: frozenset[str] = frozenset()) -> list[str]:
    """`n` distinct descriptions in English, which both models follow, none from `avoid`."""
    rng = np.random.default_rng(seed)
    out: dict[str, None] = {}
    while len(out) < n:
        who, timbre, manner, pace, accent = (
            parts[rng.integers(len(parts))] for parts in (WHO, TIMBRE, MANNER, PACE, ACCENT)
        )
        text = f"{who} with a {timbre} voice, {manner}, speaking {pace}{accent}."
        if text not in avoid:
            out[text] = None
    return list(out)
