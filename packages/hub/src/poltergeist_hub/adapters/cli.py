import asyncio
import logging
import sys
import threading
from collections.abc import AsyncIterator, Callable
from typing import Protocol

from poltergeist_hub.application.assistant import Assistant
from poltergeist_hub.application.voice import SilentMicrophoneError, Voice, VoiceError
from poltergeist_protocol import Actor
from poltergeist_sdk import Transcript

log = logging.getLogger(__name__)

MIC_SETTINGS = "System Settings → Privacy & Security → Microphone"


async def chat(assistant: Assistant, *, actor: Actor) -> None:
    """Reads phrases from stdin until EOF and writes Polter's answers to stdout."""
    async for line in _lines(prompt="> " if sys.stdin.isatty() else ""):
        if line.strip():
            answer = await assistant.answer(line, actor=actor)
            sys.stdout.write(answer.text + "\n")


class Recording(Protocol):
    def stop(self) -> None: ...

    def __aiter__(self) -> AsyncIterator[bytes]: ...


async def voice(turns: Voice, record: Callable[[], Recording], *, actor: Actor) -> None:
    """Enter starts a phrase, Enter ends it; Polter prints the answer and says it."""
    sys.stdout.write("Enter: talk, Enter again: done, Ctrl-D: quit\n")
    keys = _lines(prompt="")
    while await anext(keys, None) is not None:
        try:
            recording = record()
        except Exception as error:
            sys.stderr.write(f"polter: the microphone failed: {error}\n")
            continue
        sys.stdout.write("listening…\n")
        hearing = asyncio.create_task(turns.hear(recording))
        ended = await anext(keys, None) is None
        recording.stop()
        try:
            await _turn(turns, await hearing, actor)
        except SilentMicrophoneError as error:
            hint = f": allow it in {MIC_SETTINGS}" if sys.platform == "darwin" else ""
            sys.stderr.write(f"polter: {error}{hint}\n")
        except VoiceError as error:
            log.debug("voice turn failed", exc_info=error)
            sys.stderr.write(f"polter: {error}\n")
        if ended:
            return


async def _turn(turns: Voice, transcript: Transcript, actor: Actor) -> None:
    if not transcript.text:
        sys.stdout.write("(nothing heard)\n")
        return
    sys.stdout.write(f"> {transcript.text}\n")
    answer = await turns.answer(transcript, actor=actor)
    sys.stdout.write(answer.text + "\n")
    sys.stdout.flush()
    await turns.say(answer)


async def _lines(prompt: str) -> AsyncIterator[str]:
    # A daemon thread, not asyncio.to_thread: Ctrl-C mustn't wait for a blocked read.
    loop = asyncio.get_running_loop()
    queue = asyncio.Queue[str | None]()

    def read() -> None:
        for line in sys.stdin:
            loop.call_soon_threadsafe(queue.put_nowait, line)
        loop.call_soon_threadsafe(queue.put_nowait, None)

    threading.Thread(target=read, daemon=True).start()
    while True:
        sys.stdout.write(prompt)
        sys.stdout.flush()
        line = await queue.get()
        if line is None:
            return
        yield line
