import asyncio
import logging
import sys
import threading
from collections.abc import AsyncIterable, AsyncIterator, Callable
from typing import Any, Protocol

from poltergeist_hub.application.assistant import Assistant
from poltergeist_hub.application.listening import Listener, Phrase
from poltergeist_hub.application.voice import Voice, VoiceError, stage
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


class Speaker(Protocol):
    async def play(self, audio: AsyncIterable[bytes], sample_rate: int) -> None:
        """Plays 16-bit mono PCM as it arrives, in whole samples; returns once it's heard."""
        ...


async def voice(
    turns: Voice,
    listener: Listener,
    speaker: Speaker,
    record: Callable[[], Recording],
    *,
    actor: Actor,
) -> None:
    """Enter starts a phrase; a pause or Enter ends it. Polter prints the answer and says it."""
    done = "a pause" if listener.ends_on_pause else "Enter again"
    sys.stdout.write(f"Enter: talk, {done}: done, Ctrl-D: quit\n")
    keys = _lines(prompt="")
    key = _next(keys)
    while await key is not None:
        key = _next(keys)
        try:
            recording = record()
        except Exception as error:
            sys.stderr.write(f"polter: the microphone failed: {error}\n")
            continue
        sys.stdout.write("listening…\n")
        phrase = listener.phrase(recording)
        hearing = asyncio.create_task(turns.hear(phrase))
        either: set[asyncio.Future[Any]] = {key, hearing}
        await asyncio.wait(either, return_when=asyncio.FIRST_COMPLETED)
        recording.stop()
        ended = key.done() and key.result() is None
        if key.done() and not ended:
            key = _next(keys)  # that Enter ended the phrase; the next one starts another
        try:
            await _turn(turns, phrase, await hearing, speaker, actor)
        except VoiceError as error:
            log.debug("voice turn failed", exc_info=error)
            sys.stderr.write(f"polter: {error}\n")
        if ended:
            return


def _next(keys: AsyncIterator[str]) -> asyncio.Future[str | None]:
    """The next line, or None at EOF; pending until the user types it."""
    return asyncio.ensure_future(anext(keys, None))


async def _turn(
    turns: Voice, phrase: Phrase, transcript: Transcript, speaker: Speaker, actor: Actor
) -> None:
    if phrase.silent:
        hint = f": allow it in {MIC_SETTINGS}" if sys.platform == "darwin" else ""
        sys.stderr.write(f"polter: the microphone sent only silence{hint}\n")
        return
    if not transcript.text:
        sys.stdout.write("(nothing heard)\n")
        return
    sys.stdout.write(f"> {transcript.text}\n")
    answer = await turns.answer(transcript, actor=actor)
    sys.stdout.write(answer.text + "\n")
    sys.stdout.flush()
    with stage("text to speech"):
        await speaker.play(turns.speak(answer), turns.sample_rate)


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
