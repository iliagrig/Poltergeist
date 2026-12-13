"""This computer's mic and speaker through PortAudio; only `polter voice` imports it.

A hub without PortAudio, such as a server, still chats.
"""

import asyncio
from collections.abc import AsyncIterable, AsyncIterator

import sounddevice

from poltergeist_sdk import SAMPLE_RATE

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
        try:
            async for chunk in audio:
                await asyncio.to_thread(stream.write, chunk)
            await asyncio.to_thread(stream.stop)  # returns once the last sample is heard
        finally:
            stream.close()
