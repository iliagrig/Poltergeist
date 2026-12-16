"""Training tools follow docs/architecture/repository.md: Apache-2.0, ADR 0011's update."""

import tomllib
from pathlib import Path

import pytest

ROOT = Path(__file__).parents[2]
TOOLS = sorted(p.parent for p in (ROOT / "training").glob("*/pyproject.toml"))

each_tool = pytest.mark.parametrize("tool", TOOLS, ids=lambda t: t.relative_to(ROOT).as_posix())


def project(tool: Path) -> dict[str, object]:
    table: dict[str, object] = tomllib.loads((tool / "pyproject.toml").read_text())["project"]
    return table


def test_training_holds_tools() -> None:
    assert TOOLS


@each_tool
def test_name_follows_folder(tool: Path) -> None:
    assert project(tool)["name"] == f"felix-training-{tool.name}"


@each_tool
def test_license_is_apache(tool: Path) -> None:
    assert project(tool)["license"] == "Apache-2.0"
    assert project(tool)["license-files"] == ["LICENSE"]
    assert "Apache License" in (tool / "LICENSE").read_text()


@each_tool
def test_has_its_own_lockfile(tool: Path) -> None:
    """torch stays out of the workspace's `uv sync`."""
    assert (tool / "uv.lock").is_file()
