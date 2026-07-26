"""進度匯流排：多訂閱者各自 queue，另存 history 供回放。"""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator

from safepaste.pipeline.models import StageEvent


class ProgressBus:
    def __init__(self) -> None:
        self.history: list[StageEvent] = []
        self._queues: list[asyncio.Queue[StageEvent]] = []

    def emit(self, event: StageEvent) -> None:
        self.history.append(event)
        for queue in self._queues:
            queue.put_nowait(event)

    async def subscribe(self) -> AsyncIterator[StageEvent]:
        queue: asyncio.Queue[StageEvent] = asyncio.Queue()
        self._queues.append(queue)
        try:
            while True:
                yield await queue.get()
        finally:
            self._queues.remove(queue)
