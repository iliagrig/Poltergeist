"""This computer's mic and speaker through PortAudio; imported only once the node runs.

Tests and `--help` run without PortAudio.
"""

import asyncio
from collections.abc import AsyncIterable, AsyncIterator

import sounddevice

from poltergeist_protocol import SAMPLE_RATE

CHUNK = SAMPLE_RATE // 10
"""Samples per chunk: 100 ms."""


class Recording:
    """The default mic, from now until `stop`; what it recorded before `stop` still comes."""

    def __init__(self) -> None:
        self._loop = loop = asyncio.get_running_loop()
        self._chunks = asyncio.Queue[bytes | None]()

        def recorded(data: memoryview, frames: int, time: object, status: object) -> None:  # noqa: ARG001 - PortAudio's signature
            loop.call_soon_threadsafe(self._chunks.put_nowait, bytes(data))

        self._stream = sounddevice.RawInputStream(
            samplerate=SAMPLE_RATE, channels=1, dtype="int16", blocksize=CHUNK, callback=recorded
        )
        self._stream.start()

    def stop(self) -> None:
        self._stream.close()
        # After the chunks PortAudio has already handed over, not before them.
        self._loop.call_soon(self._chunks.put_nowait, None)

    async def __aiter__(self) -> AsyncIterator[bytes]:
        while (chunk := await self._chunks.get()) is not None:
            yield chunk


class Speaker:
    """The default output device."""

    async def play(self, audio: AsyncIterable[bytes], sample_rate: int) -> None:
        stream = sounddevice.RawOutputStream(samplerate=sample_rate, channels=1, dtype="int16")
        stream.start()
        busy: asyncio.Future[object] | None = None
        try:
            async for chunk in audio:
                busy = asyncio.ensure_future(asyncio.to_thread(stream.write, chunk))
                await asyncio.shield(busy)
            busy = asyncio.ensure_future(asyncio.to_thread(stream.stop))
            await asyncio.shield(busy)  # returns once the last sample is heard
        finally:
            if busy:
                await asyncio.wait([busy])  # PortAudio can't close a stream another thread uses
            stream.close()  # drops what's still unheard, when the link to the hub is lost
