"""`felix-wakeword rate` and `bake`: docs/architecture/wakeword.md#rating-and-baking-a-word."""

import argparse
import logging
import re
import sys
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

from livekit.wakeword_train.encoders import PretrainedEncoder, load_pretrained
from livekit.wakeword_train.loop import default_aug, default_device

from . import model, pools
from .calibration import FALSE_ALARMS, Negatives, negatives
from .rating import Rating, rate
from .sources import source
from .spelling import STRESS, bare, candidates, latin
from .voices import Silero, Voices

logger = logging.getLogger(__name__)

VOWELS = re.compile("[аеёиоуыэюя]", re.IGNORECASE)
CYRILLIC = re.compile("[а-яё]", re.IGNORECASE)  # noqa: RUF001 - Cyrillic


@dataclass(frozen=True)
class Tools:
    encoder: PretrainedEncoder
    voices: Voices
    negatives: Negatives


def load_tools() -> Tools:
    source("encoders")
    encoder = load_pretrained("standard")
    device = default_device()
    logger.info("calibration audio: rooms, noise and codecs on %s", device)
    negs = negatives(pools.load(), default_aug(encoder.det), device)
    return Tools(encoder, Silero(), negs)


def rate_word(tools: Tools, word: str, baked: str | None = None) -> Rating:
    if STRESS not in word and len(VOWELS.findall(word)) > 1:
        logger.warning("%s: no stress mark, so Silero guesses it. Mark it: Ф+еликс", word)
    spellings = [baked] if baked else candidates(word)
    logger.info("rating %s: baking %s", bare(word), ", ".join(spellings))
    return rate(tools.encoder, word, spellings, tools.voices.say(word), tools.negatives)


def line(rating: Rating) -> str:
    alarms = f"{FALSE_ALARMS:g} false alarm{'s' if FALSE_ALARMS != 1 else ''} an hour"
    return (
        f"{bare(rating.word):<10} as {rating.baked:<10} "
        f"catches {rating.caught:.0%} at {alarms}: {rating.verdict}"
    )


def default_name(rating: Rating) -> str:
    """A file name: the baked spelling if it's Latin, else the plainest transliteration."""
    if rating.baked.isascii():
        return rating.baked
    return latin(rating.word)[0]


def main(argv: Sequence[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="felix-wakeword", description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    rate_cmd = commands.add_parser("rate", help="rate words, best spelling each")
    rate_cmd.add_argument("words", nargs="+", metavar="word", help="«Ф+еликс»: + marks the stress")
    bake_cmd = commands.add_parser("bake", help="rate a word and write its model")
    bake_cmd.add_argument("word")
    bake_cmd.add_argument("--as", dest="baked", help="bake for this spelling, don't search")
    bake_cmd.add_argument("--name", help="file name; default: the baked spelling")
    bake_cmd.add_argument(
        "--spelling", action="append", default=[], help="another way STT writes it, for the hub"
    )
    bake_cmd.add_argument("--out", type=Path, default=Path(), help="folder; default: here")
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(message)s", stream=sys.stderr)

    words = args.words if args.command == "rate" else [args.word]
    if latin_only := [w for w in words if not CYRILLIC.search(w)]:
        parser.error(
            f"write {', '.join(latin_only)} in Cyrillic: the rating's voices read only that"
        )
    tools = load_tools()
    if args.command == "rate":
        for word in args.words:
            print(line(rate_word(tools, word)))  # noqa: T201 - the command's output
        return
    rating = rate_word(tools, args.word, args.baked)
    name = args.name or default_name(rating)
    spellings = [
        bare(rating.word).lower(),
        *[rating.baked] * rating.baked.isascii(),
        *args.spelling,
    ]
    det = tools.encoder.bake(rating.baked)
    onnx, meta = model.write(det, rating, name, args.out, spellings)
    sure = f"sure above {rating.sure:.2f}" if rating.sure is not None else "never sure"
    print(f"{onnx.name}, {meta.name}: catches {rating.caught:.0%}, {sure}")  # noqa: T201
