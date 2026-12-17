"""Enter starts a phrase; a pause or Enter ends it. See docs/architecture/node.md#goal."""

import asyncio
import sys
import threading
from collections.abc import AsyncIterator, Callable
from typing import Any, Protocol

from felix_node.application.listening import DetectionError, Listener
from felix_node.application.talk import (
    Hub,
    HubUnreachableError,
    Outcome,
    Speaker,
    TurnError,
)

MIC_SETTINGS = "System Settings → Privacy & Security → Microphone"


class Recording(Protocol):
    def stop(self) -> None: ...

    def __aiter__(self) -> AsyncIterator[bytes]: ...


async def talk(
    hub: Hub, listener: Listener, speaker: Speaker, record: Callable[[], Recording]
) -> None:
    """Until Ctrl-D: each phrase goes to the hub, and its answer plays."""
    done = "a pause" if listener.ends_on_pause else "Enter again"
    _say(f"Enter: talk, {done}: done, Ctrl-D: quit")
    keys = _lines()
    key = _next(keys)
    while await key is not None:
        key = _next(keys)
        if not hub.online:
            _error("felix-node: hub unreachable")
            continue
        await hub.quiet()
        try:
            recording = record()
        except Exception as error:
            _error(f"felix-node: the microphone failed: {error}")
            continue
        _say("listening…")
        phrase = listener.phrase(recording)
        asking = asyncio.create_task(hub.turn(phrase, speaker))
        ended = asyncio.create_task(phrase.ended.wait())
        either: set[asyncio.Future[Any]] = {key, ended, asking}
        await asyncio.wait(either, return_when=asyncio.FIRST_COMPLETED)
        recording.stop()
        ended.cancel()
        quitting = key.done() and key.result() is None
        if key.done() and not quitting:
            key = _next(keys)  # that Enter ended the phrase; the next one starts another
        try:
            outcome = await asking
        except HubUnreachableError as error:
            _error(f"felix-node: hub unreachable: {error}")
        except (TurnError, DetectionError) as error:
            _error(f"felix-node: {error}")
        else:
            _report(outcome, silent=phrase.silent)
        if quitting:
            return


def _report(outcome: Outcome, *, silent: bool) -> None:
    if silent:
        hint = f": allow it in {MIC_SETTINGS}" if sys.platform == "darwin" else ""
        _error(f"felix-node: the microphone sent only silence{hint}")
    elif outcome is Outcome.NOTHING_HEARD:
        _say("(nothing heard)")
    elif outcome is Outcome.FAILED:
        _error("felix-node: the hub couldn't answer; its console says why")


def _next(keys: AsyncIterator[str]) -> asyncio.Future[str | None]:
    """The next line, or None at EOF; pending until the user types it."""
    return asyncio.ensure_future(anext(keys, None))


async def _lines() -> AsyncIterator[str]:
    # A daemon thread, not asyncio.to_thread: Ctrl-C mustn't wait for a blocked read.
    loop = asyncio.get_running_loop()
    queue = asyncio.Queue[str | None]()

    def read() -> None:
        for line in sys.stdin:
            loop.call_soon_threadsafe(queue.put_nowait, line)
        loop.call_soon_threadsafe(queue.put_nowait, None)

    threading.Thread(target=read, daemon=True).start()
    while (line := await queue.get()) is not None:
        yield line


def _say(line: str) -> None:
    sys.stdout.write(line + "\n")
    sys.stdout.flush()


def _error(line: str) -> None:
    sys.stderr.write(line + "\n")
