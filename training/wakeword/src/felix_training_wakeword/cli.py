"""`felix-wakeword rate`, `bake` and `train`: docs/architecture/wakeword.md."""

import argparse
import logging
import re
import sys
import time
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

from livekit.wakeword_train.encoders import PretrainedEncoder, load_pretrained
from livekit.wakeword_train.loop import default_aug, default_device

from . import model, pools
from .calibration import FALSE_ALARMS, Negatives, negatives
from .clips import (
    Clip,
    Script,
    SileroModel,
    clone_orders,
    eval_orders,
    make,
    samples,
    training_orders,
)
from .hearing import Ear
from .rating import Rating, rate
from .sources import CACHE, source
from .spelling import STRESS, bare, candidates, latin
from .texts import CONFUSABLES
from .training import STEPS, Baked, Outcome, train_word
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
    parser = _parser()
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(message)s", stream=sys.stderr)

    words = args.words if args.command == "rate" else [args.word]
    if latin_only := [w for w in words if not CYRILLIC.search(w)]:
        parser.error(
            f"write {', '.join(latin_only)} in Cyrillic: the rating's voices read only that"
        )
    if args.command == "train" and not confusables(args):
        parser.error(f"name words {bare(args.word)} mustn't be taken for: --confusable")
    tools = load_tools()
    if args.command == "rate":
        for word in args.words:
            print(line(rate_word(tools, word)))  # noqa: T201 - the command's output
        return
    rating = rate_word(tools, args.word, args.baked)
    if args.command == "train":
        train(tools, rating, args)
        return
    det = tools.encoder.bake(rating.baked)
    onnx, meta = model.write(det, rating, name_of(rating, args), args.out, about(rating, args))
    sure = f"sure above {rating.sure:.2f}" if rating.sure is not None else "never sure"
    print(f"{onnx.name}, {meta.name}: catches {rating.caught:.0%}, {sure}")  # noqa: T201


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="felix-wakeword", description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    rate_cmd = commands.add_parser("rate", help="rate words, best spelling each")
    rate_cmd.add_argument("words", nargs="+", metavar="word", help="«Ф+еликс»: + marks the stress")
    for command, what in (
        ("bake", "rate a word and write its model"),
        ("train", "train a word on many voices; write its model if evals improve"),
    ):
        cmd = commands.add_parser(command, help=what)
        cmd.add_argument("word")
        cmd.add_argument("--as", dest="baked", help="bake for this spelling, don't search")
        cmd.add_argument("--name", help="file name; default: the baked spelling")
        cmd.add_argument(
            "--spelling", action="append", default=[], help="another way STT writes it, for the hub"
        )
        cmd.add_argument("--out", type=Path, default=Path(), help="folder; default: here")
    train_cmd = commands.choices["train"]
    train_cmd.add_argument(
        "--confusable", action="append", default=[], help="a word it mustn't be taken for"
    )
    train_cmd.add_argument(
        "--scale", type=float, default=1.0, help="share of clips and steps: 0.01 tries a run"
    )
    return parser


def confusables(args: argparse.Namespace) -> tuple[str, ...]:
    return (*CONFUSABLES.get(bare(args.word).lower(), ()), *args.confusable)


def name_of(rating: Rating, args: argparse.Namespace) -> str:
    return str(args.name or default_name(rating))


def about(rating: Rating, args: argparse.Namespace) -> dict[str, object]:
    spellings = [bare(rating.word).lower(), *[rating.baked] * rating.baked.isascii()]
    return {"spellings": list(dict.fromkeys([*spellings, *args.spelling]))}


def train(tools: Tools, rating: Rating, args: argparse.Namespace) -> None:
    name, word, scale = name_of(rating, args), rating.word, args.scale
    qwen, voxcpm = Script("qwen3_tts"), Script("voxcpm2")
    orders = training_orders(qwen, SileroModel(), scale)
    train_clips = make(word, confusables(args), orders, Ear, f"{name}/train")
    orders = eval_orders(voxcpm, qwen, scale)
    eval_clips = make(word, confusables(args), orders, Ear, f"{name}/eval")
    orders = clone_orders(Script("cosyvoice3"), eval_clips, f"{name}/eval", scale)
    eval_clips += make(word, confusables(args), orders, Ear, f"{name}/eval")
    folder = CACHE / "clips" / name
    listen = samples([*train_clips, *eval_clips], folder / "listen")
    print(f"clips to train on: {_counts(train_clips)}")  # noqa: T201
    print(f"clips for evals: {_counts(eval_clips)}; to listen to: {listen}")  # noqa: T201
    started = time.monotonic()
    steps = max(1, round(STEPS * scale))
    baked = Baked(tools.encoder, rating, tools.voices.say(word), tools.negatives)
    outcome = train_word(baked, (train_clips, eval_clips), folder, steps)
    print(f"training and evals: {steps} steps, {(time.monotonic() - started) / 60:.0f} min")  # noqa: T201
    print("\n".join(report(outcome)))  # noqa: T201
    if not outcome.ships:
        print("evals didn't improve: kept the baked model")  # noqa: T201
        return
    trained = outcome.evals["trained"]
    evals = {"misses": round(trained.misses, 3), "false_alarms": round(trained.false_alarms, 2)}
    onnx, meta = model.write(
        outcome.trained, outcome.rating, name, args.out, {**about(rating, args), "evals": evals}
    )
    print(f"{onnx.name}, {meta.name}")  # noqa: T201


def _counts(clips: Sequence[Clip]) -> str:
    kinds: dict[str, int] = {}
    for clip in clips:
        kinds[clip.job.kind] = kinds.get(clip.job.kind, 0) + 1
    return ", ".join(f"{n} {kind}" for kind, n in kinds.items())


def report(outcome: Outcome) -> list[str]:
    """Each detector at its 0.5, and at one false alarm an hour on the eval negatives."""
    rows = [
        f"{'':<8}{'misses':>8}{'alarms/h':>10}{'misses at 1/h':>15}{'confusables':>13}"
        f"{'held-out Qwen':>15}"
    ]
    for name, r in outcome.evals.items():
        diag = outcome.diagnostic.get(name)
        rows.append(
            f"{name:<8}{r.misses:>8.1%}{r.false_alarms:>10.2f}{r.misses_at_target:>15.1%}"
            f"{r.confusables:>13.1%}{f'{diag.misses:.1%}' if diag else '-':>15}"
        )
    return rows
