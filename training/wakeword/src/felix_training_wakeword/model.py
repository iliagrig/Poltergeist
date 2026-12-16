"""A rated word's model: the streaming ONNX file a node runs, and the JSON that describes it."""

import json
from pathlib import Path

from livekit.wakeword_train.encoders import PretrainedEncoder
from livekit.wakeword_train.export import calibrate, export_streaming

from .rating import TEMPERATURE, Rating
from .spelling import bare


def write(
    encoder: PretrainedEncoder, rating: Rating, name: str, out: Path, spellings: list[str]
) -> tuple[Path, Path]:
    """`<name>.onnx` and `<name>.json` in `out`: a score of 0.5 is the rating's threshold."""
    out.mkdir(parents=True, exist_ok=True)
    det = calibrate(encoder.bake(rating.baked).cpu(), rating.calibration.threshold, TEMPERATURE)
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
        "spellings": list(dict.fromkeys(spellings)),
    }
    meta = out / f"{name}.json"
    meta.write_text(json.dumps(description, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return model, meta
