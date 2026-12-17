import json
import subprocess
import sys
from pathlib import Path
from typing import TYPE_CHECKING

import numpy as np
import pytest

from felix_training_wakeword import clips
from felix_training_wakeword.clips import (
    Clip,
    Job,
    Order,
    clone_orders,
    make,
    plan,
    samples,
    watch,
)
from felix_training_wakeword.corpora import SAMPLE_RATE
from felix_training_wakeword.hearing import Span

if TYPE_CHECKING:
    from conftest import Hears, Hum

CONFUSABLES = ("Феникс", "Алекс")
pytestmark = pytest.mark.usefixtures("cache")


def test_keeps_what_whisper_hears_say_its_phrase(order: Order, hears: Hears) -> None:
    kept = make("Ф+еликс", CONFUSABLES, [order], lambda: hears, "felix")

    assert {c.job.kind for c in kept} == {"positive"}, "the rest were heard naming the word"
    assert all(c.span.end == pytest.approx(0.8) for c in kept)


def test_whisper_hears_each_clip_once(order: Order, hum: Hum, hears: Hears) -> None:
    make("Ф+еликс", CONFUSABLES, [order], lambda: hears, "felix")
    hum.said.clear()
    calls = hears.calls

    make("Ф+еликс", CONFUSABLES, [order], lambda: pytest.fail("loaded Whisper"), "felix")

    assert not hum.said
    assert hears.calls == calls


def test_only_silero_reads_stress_marks(order: Order, hum: Hum) -> None:
    plain = plan("Ф+еликс", CONFUSABLES, order, seed=0)
    stressed = plan("Ф+еликс", CONFUSABLES, Order(hum, ["ru_x"], 4, stress=True), seed=0)

    assert not any("+" in j.text for j in plain)
    assert all("Ф+еликс" in j.text for j in stressed)


def test_a_plan_is_the_same_each_time(order: Order) -> None:
    assert plan("Ф+еликс", CONFUSABLES, order, 3) == plan("Ф+еликс", CONFUSABLES, order, 3)


def test_samples_are_named_by_what_they_say(order: Order, hears: Hears, tmp_path: Path) -> None:
    kept = make("Ф+еликс", CONFUSABLES, [order], lambda: hears, "felix")

    names = [p.name for p in samples(kept, tmp_path / "listen", n=2).iterdir()]

    assert len(names) == 2
    assert all(n.startswith("hum-positive-") and "Феликс" in n for n in names)


def test_clones_each_voxcpm_voice_from_its_longest_clip(hum: Hum) -> None:
    def clip(model: str, voice: str, seconds: float, text: str) -> Clip:
        job = Job(text, "positive", text, "Феликс", voice, "ru")
        return Clip(model, job, np.zeros(int(seconds * SAMPLE_RATE), np.float32), Span(0, 1))

    eval_clips = [
        clip("voxcpm2", "calm", 2.0, "Феликс."),
        clip("voxcpm2", "calm", 3.0, "Феликс, который час?"),
        clip("voxcpm2", "husky", 1.0, "Феликс!"),
        clip("qwen3_tts", "bright", 4.0, "Феликс, свет."),
    ]

    (order,) = clone_orders(hum, eval_clips, "felix/eval")

    refs = [json.loads(v) for v in order.voices]
    assert [r["text"] for r in refs] == ["Феликс, который час?"], "too short, or not VoxCPM2's"
    assert refs[0]["wav"].endswith("felix/eval/voxcpm2/Феликс, который час?.wav")
    assert order.evals


HANGS = """
import subprocess, sys, time
open(sys.argv[1], "w").write(str(subprocess.Popen(["sleep", "60"]).pid))
time.sleep(60)
"""


def test_a_hung_run_is_killed_with_its_children(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(clips, "STARTING", 0.3)
    monkeypatch.setattr(clips, "POLL", 0.05)
    child, out = tmp_path / "child", tmp_path / "clips"
    out.mkdir()
    run = subprocess.Popen([sys.executable, "-c", HANGS, str(child)], start_new_session=True)

    assert watch(run, out) < 0, "killed"
    ps = ["ps", "-p", child.read_text(), "-o", "stat="]
    assert subprocess.run(ps, capture_output=True, text=True, check=False).stdout.strip() in {
        "",
        "Z",
    }, "uv's Python is killed too"
