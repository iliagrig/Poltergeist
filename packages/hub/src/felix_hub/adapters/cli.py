import asyncio
import sys
import threading
from collections.abc import AsyncIterator

from felix_hub.application.assistant import Answer, Assistant
from felix_hub.application.jobs import Jobs
from felix_protocol import Actor


async def chat(assistant: Assistant, jobs: Jobs, *, actor: Actor) -> None:
    """Reads phrases from stdin until EOF and writes Felix's answers to stdout, and each job
    once it's due."""
    prompt = "> " if sys.stdin.isatty() else ""
    announcing = asyncio.create_task(jobs.run(_Printer(prompt, actor.node)))
    try:
        async for line in _lines(prompt):
            if line.strip():
                answer = await assistant.answer(line, actor=actor)
                async for piece in answer:
                    sys.stdout.write(piece)
                    sys.stdout.flush()
                sys.stdout.write("\n")
    finally:
        announcing.cancel()


class _Printer:
    """Says a job by printing it: chat has no nodes, and all its jobs are its own."""

    def __init__(self, prompt: str, node: str) -> None:
        self._prompt = prompt
        self.connected = frozenset({node})

    async def any_connected(self, *, within: float) -> bool:  # noqa: ARG002 - the port's signature
        return True

    async def announce(self, node: str, answer: Answer, *, within: float) -> bool:  # noqa: ARG002 - the port's signature
        text = await answer.text()
        # Over the prompt the user sees, which then comes back.
        sys.stdout.write(f"\r{text}\n{self._prompt}" if self._prompt else text + "\n")
        sys.stdout.flush()
        return True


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
