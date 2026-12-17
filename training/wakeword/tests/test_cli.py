import json
from pathlib import Path
from unittest.mock import Mock

import numpy as np
import onnxruntime as ort
import pytest
from livekit.wakeword_train.encoders import PretrainedEncoder

from felix_training_wakeword import cli, model
from felix_training_wakeword.calibration import Calibration, Negatives
from felix_training_wakeword.evals import Result
from felix_training_wakeword.rating import Rating
from felix_training_wakeword.training import Outcome
from felix_training_wakeword.voices import Voices


@pytest.fixture
def tools(
    encoder: PretrainedEncoder, negs: Negatives, voices: Voices, monkeypatch: pytest.MonkeyPatch
) -> cli.Tools:
    loaded = cli.Tools(encoder, voices, negs)
    monkeypatch.setattr(cli, "load_tools", lambda: loaded)
    return loaded


def rating(caught: float, baked: str = "felix") -> Rating:
    return Rating("Ф+еликс", baked, caught, Calibration(1.0, 2.0), np.zeros(4), 1.0)


@pytest.mark.usefixtures("tools")
def test_rate_prints_a_line_a_word(capsys: pytest.CaptureFixture[str]) -> None:
    cli.main(["rate", "Ф+еликс", "Тимоф+ей"])

    lines = capsys.readouterr().out.splitlines()
    assert [line.split()[0] for line in lines] == ["Феликс", "Тимофей"]
    assert all("at 1 false alarm an hour" in line for line in lines)


def test_a_word_in_latin_is_refused_before_anything_loads(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(cli, "load_tools", lambda: pytest.fail("loaded the tools"))

    with pytest.raises(SystemExit):
        cli.main(["rate", "Ф+еликс", "Jarvis"])

    assert "write Jarvis in Cyrillic" in capsys.readouterr().err


def test_a_line_says_what_the_rating_means() -> None:
    assert cli.line(rating(0.96)).endswith("catches 96% at 1 false alarm an hour: good")
    assert cli.line(rating(0.5)).endswith("poor, pick another word")


def test_a_cyrillic_spelling_names_the_file_in_latin() -> None:
    assert cli.default_name(rating(0.9, baked="феликс")) == "feliks"


@pytest.mark.usefixtures("tools")
def test_bake_writes_a_model_a_node_can_stream(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    cli.main(["bake", "Ф+еликс", "--as", "felix", "--spelling", "феликса", "--out", str(tmp_path)])

    assert capsys.readouterr().out.startswith("felix.onnx, felix.json: catches ")
    meta = json.loads((tmp_path / "felix.json").read_text())
    assert meta["word"] == "Феликс"
    assert meta["baked"] == "felix"
    assert meta["threshold"] == 0.5
    assert meta["spellings"] == ["феликс", "felix", "феликса"]
    session = ort.InferenceSession(str(tmp_path / "felix.onnx"))
    state = {
        i.name: np.zeros(i.shape, np.int64 if i.name == "step" else np.float32)
        for i in session.get_inputs()
        if i.name != "chunk"
    }
    score = session.run(["score"], {"chunk": np.zeros((1, 1280), np.float32), **state})[0]
    assert 0 <= float(score.squeeze()) <= 1


def test_train_wants_confusables_for_a_word_it_has_none_for(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(cli, "load_tools", lambda: pytest.fail("loaded the tools"))

    with pytest.raises(SystemExit):
        cli.main(["train", "Тимоф+ей"])

    assert "--confusable" in capsys.readouterr().err


def test_a_trained_model_reports_evals_not_its_rating(
    encoder: PretrainedEncoder, tmp_path: Path
) -> None:
    about = {"spellings": ["феликс"], "evals": {"misses": 0.04, "false_alarms": 0.9}}

    model.write(encoder.bake("felix"), rating(0.99), "felix", tmp_path, about)

    meta = json.loads((tmp_path / "felix.json").read_text())
    assert "rating" not in meta
    assert meta["evals"] == {"misses": 0.04, "false_alarms": 0.9}


def test_the_report_puts_baked_and_trained_side_by_side() -> None:
    def r(misses: float) -> Result:
        return Result(misses, 1.0, misses, 0.1)

    outcome = Outcome(
        Mock(), rating(0.9), {"baked": r(0.3), "trained": r(0.04)}, {"trained": r(0.01)}
    )

    lines = cli.report(outcome)

    assert lines[1].split()[:2] == ["baked", "30.0%"]
    assert lines[2].split()[-1] == "1.0%"
    assert outcome.ships
