"""Images hold what their role runs and nothing secret: docs/architecture/deployment.md."""

import re
from importlib.metadata import entry_points
from pathlib import Path

from poltergeist_hub.bootstrap import runs
from poltergeist_runtime.plugins import ENTRY_POINT_GROUP
from poltergeist_sdk import Plugin

ROOT = Path(__file__).parents[2]


def test_the_hub_image_installs_the_hub_and_every_plugin_it_runs() -> None:
    dockerfile = (ROOT / "deploy" / "docker" / "hub.Dockerfile").read_text()
    installed = set(re.findall(r"--package ([\w-]+)", dockerfile))
    plugins = {
        entry.dist.name
        for entry in entry_points(group=ENTRY_POINT_GROUP)
        if entry.dist and isinstance(plugin := entry.load(), Plugin) and runs(plugin)
    }
    assert installed == {"poltergeist-hub", *plugins}


def test_the_build_context_takes_only_what_it_lists() -> None:
    rules = [
        line
        for line in (ROOT / ".dockerignore").read_text().splitlines()
        if line and not line.startswith("#")
    ]
    assert rules[0] == "*", "a file nobody listed, such as .env, stays out"
    assert not [rule for rule in rules if ".env" in rule]
