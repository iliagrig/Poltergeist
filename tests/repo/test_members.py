"""Workspace members follow docs/architecture/repository.md#naming."""

import tomllib
from pathlib import Path
from typing import Any

import pytest

ROOT = Path(__file__).parents[2]
WORKSPACE = tomllib.loads((ROOT / "pyproject.toml").read_text())["tool"]["uv"]["workspace"]
CONTRACTS = {"poltergeist-sdk", "poltergeist-protocol"}
MEMBERS = sorted(path for glob in WORKSPACE["members"] for path in ROOT.glob(glob) if path.is_dir())

each_member = pytest.mark.parametrize(
    "member", MEMBERS, ids=lambda m: m.relative_to(ROOT).as_posix()
)


def distribution_name(member: Path) -> str:
    return "-".join(["poltergeist", *member.relative_to(ROOT).parts[1:]])


def project(member: Path) -> dict[str, Any]:
    table: dict[str, Any] = tomllib.loads((member / "pyproject.toml").read_text())["project"]
    return table


def test_workspace_globs_match_members() -> None:
    assert MEMBERS


@each_member
def test_name_follows_folder(member: Path) -> None:
    assert project(member)["name"] == distribution_name(member)


@each_member
def test_ships_typed_package(member: Path) -> None:
    package = distribution_name(member).replace("-", "_")
    assert (member / "src" / package / "py.typed").is_file()


@each_member
def test_license_follows_adr_0011(member: Path) -> None:
    meta = project(member)
    if meta["name"] in CONTRACTS:
        assert meta["license"] == "Apache-2.0"
        assert meta["license-files"] == ["LICENSE"]
        assert "Apache License" in (member / "LICENSE").read_text()
    else:
        assert meta["license"] == "AGPL-3.0-only"


@each_member
def test_import_linter_covers_member(member: Path) -> None:
    """A new package adds its contracts in the same change: docs/architecture/repository.md."""
    linter = tomllib.loads((ROOT / "pyproject.toml").read_text())["tool"]["importlinter"]
    assert distribution_name(member).replace("-", "_") in linter["root_packages"]
