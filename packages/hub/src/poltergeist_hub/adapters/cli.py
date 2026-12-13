import asyncio
import sys
import threading
from collections.abc import AsyncIterator

from poltergeist_hub.application.assistant import Assistant
from poltergeist_protocol import Actor


async def chat(assistant: Assistant, *, language: str, actor: Actor) -> None:
    """Reads phrases from stdin until EOF and writes Polter's answers to stdout."""
    async for line in _lines(prompt="> " if sys.stdin.isatty() else ""):
        if line.strip():
            sys.stdout.write(await assistant.answer(line, language=language, actor=actor) + "\n")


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
