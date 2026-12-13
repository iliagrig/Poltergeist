# Write a plugin

A plugin is a Python package that exposes a `Plugin` through the `poltergeist.plugins` entry point. The smallest complete one is [clock](../../plugins/skill/clock/).

## Layout

```
plugins/skill/clock/
├── pyproject.toml
├── src/poltergeist_skill_clock/
│   ├── __init__.py          # the plugin and its commands
│   └── replies/en.toml      # what Polter answers, one file per language
└── tests/
```

Folder and package names follow the [naming rules](../architecture/repository.md#naming).

## Register

```toml
[project.entry-points."poltergeist.plugins"]
clock = "poltergeist_skill_clock:plugin"
```

The entry point's name is the plugin's name.

## Commands

```python
plugin = Plugin("clock", replies=files(__name__) / "replies")


@plugin.command(examples=["what time is it", "what's the time"])
async def now() -> CurrentTime:
    """Tell the current time."""
    return CurrentTime(time=datetime.now(UTC))
```

- The command's name is `<plugin>.<function>`: `clock.now`.
- Parameters are picked by type, so ask only for what you use: a `Context` parameter gets the caller, a pydantic model gets the arguments.
- Return a reply kind such as `CurrentTime` when one fits, else a pydantic model or `None`. Callers get it as JSON.
- The docstring describes the command; `examples` are phrases that run it.
- Raise `CommandError(code, message)` for a failure the user should hear about.

## Replies

```toml
# replies/en.toml
now = "It's {time:time}."
```

Fields are the result's fields. A format spec says how to say a value:

| Spec | Value | Says |
|---|---|---|
| `time` | ISO 8601 timestamp | Time of day in the home zone, `14:05` |
| none | Any | The value as is |

## Test

Handlers stay plain functions, so call them directly. `FakeContext` from `poltergeist_sdk.testing` stands in for the hub.

```python
def test_now_is_aware() -> None:
    assert asyncio.run(now()).time.tzinfo is not None
```

## Try

```sh
uv sync
uv run polter chat
```

In this repo, also add the package to import-linter in `pyproject.toml`; `tests/repo/` fails until you do.
