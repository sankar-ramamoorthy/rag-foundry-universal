"""Caller disconnect as the cancellation signal (spec 022 FR-010, slice 6, C1).

A caller cancels a call by closing its HTTP request. The completion handler reads
the body first, and that read is the only consumer of the request's receive channel
until it ends. Only then does a watcher start to wait for the ASGI ``http.disconnect``
message, so there is never more than one reader.

The watcher is a task, and the exchange stays in the handler's own task. That is the
point: the dispatch authorization, the arming below and the first step of the
exchange are one run of synchronous code, so nothing the watcher does can run between
the last authorization and the send. When the disconnect arrives while the exchange
is armed, the watcher cancels the handler's task; the transport closes its client on
the way out and says how far the attempt had got (``transport.AttemptCancelled``).
Outside the exchange the watcher only records the fact.

This is not a cancellation protocol: there is no endpoint, no provider job and no
promise that the provider stops or does not bill.
"""

from __future__ import annotations

import asyncio
from typing import Optional

from fastapi import Request


class Watch:
    def __init__(self, request: Request) -> None:
        self._request = request
        self._task: Optional[asyncio.Task] = None
        self._target: Optional[asyncio.Task] = None
        self.gone = False  # a disconnect was seen
        self.armed = False  # the exchange is running and may be cancelled
        self.fired = False  # this watcher cancelled the handler

    async def gone_before_send(self) -> bool:
        """True if the caller is already gone. Called once, after the body has been
        read and before the watcher starts, so it is the only reader at that moment."""
        self.gone = await self._request.is_disconnected()
        return self.gone

    def start(self) -> None:
        """Begin watching. Synchronous: creating the task is not a suspension."""
        self._target = asyncio.current_task()
        self._task = asyncio.get_running_loop().create_task(self._run())

    def arm(self) -> None:
        self.armed = True

    def disarm(self) -> None:
        self.armed = False

    async def _run(self) -> None:
        while True:
            message = await self._request.receive()
            if message.get("type") != "http.disconnect":
                continue  # nothing else is expected after the body; ignore it
            self.gone = True
            if self.armed and not self.fired and self._target is not None:
                self.fired = True
                self._target.cancel()
            return

    def ours(self) -> bool:
        """Whether the cancellation in progress is this watcher's, and only its.

        Takes back the cancellation request the watcher made. If anything else also
        cancelled the task (a shutdown, say), the answer is no and the caller must
        let that cancellation propagate.
        """
        task = asyncio.current_task()
        if not self.fired or task is None:
            return False
        task.uncancel()
        return task.cancelling() == 0

    async def stop(self) -> None:
        """End the watcher and wait for it, so none survives the call."""
        task = self._task
        if task is None:
            return
        self._task = None
        if not task.done():
            task.cancel()
        await asyncio.wait({task})
