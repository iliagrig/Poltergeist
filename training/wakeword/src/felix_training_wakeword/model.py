"""A rated word's model: the streaming ONNX file a node runs, and the JSON that describes it."""

import copy
import json
from collections.abc import Mapping
from pathlib import Path

from livekit.wakeword_train.export import calibrate, export_streaming
from livekit.wakeword_train.nn import Detector

from .rating import TEMPERATURE, Rating
from .spelling import bare


def write(
    det: Detector, rating: Rating, name: str, out: Path, about: Mapping[str, object]
) -> tuple[Path, Path]:
    """`<name>.onnx` and `<name>.json` in `out`: a score of 0.5 is the rating's threshold.

    `about`: the rest of the JSON, the spellings at least. With `evals`, a trained word's: its
    rating on the Silero voices it trained on means nothing.
    """
    out.mkdir(parents=True, exist_ok=True)
    det = calibrate(copy.deepcopy(det).cpu(), rating.calibration.threshold, TEMPERATURE)
    model = export_streaming(
        det,
        out / f"{name}.onnx",
        metadata={"format": "livekit-wakeword-v2", "word": bare(rating.word)},
    )
    description = {
        "word": bare(rating.word),
        "baked": rating.baked,
        "rating": round(rating.caught, 2),
        "threshold": 0.5,
        "sure": rating.sure,
        "pre_roll": rating.pre_roll,
        **about,
    }
    if "evals" in about:
        del description["rating"]
    meta = out / f"{name}.json"
    meta.write_text(json.dumps(description, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return model, meta
