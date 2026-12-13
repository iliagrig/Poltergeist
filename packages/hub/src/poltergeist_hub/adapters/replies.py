import tomllib
from collections.abc import Iterable
from importlib.resources import files

from poltergeist_sdk import Plugin


def load_templates(plugins: Iterable[Plugin], language: str) -> dict[str, str]:
    """The hub's own replies under `hub.`, then every plugin's."""
    own = files("poltergeist_hub") / "replies" / f"{language}.toml"
    templates = {f"hub.{key}": str(value) for key, value in tomllib.loads(own.read_text()).items()}
    for plugin in plugins:
        templates |= plugin.replies(language)
    return templates
