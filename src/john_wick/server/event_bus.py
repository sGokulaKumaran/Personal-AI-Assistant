"""Thread-safe EventBus fanning out sidecar events to asyncio WebSocket clients."""

from __future__ import annotations

import asyncio
import threading
from typing import Any, Callable

from john_wick.server.protocol import Evt


class EventBus:
    """Bridges synchronous audio/scheduler worker threads to async WS subscribers."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._loop: asyncio.AbstractEventLoop | None = None
        self._subscribers: set[asyncio.Queue[str]] = set()
        self._local_listeners: list[Callable[[str, dict[str, Any]], None]] = []

    def bind_loop(self, loop: asyncio.AbstractEventLoop) -> None:
        with self._lock:
            self._loop = loop

    def subscribe(self) -> asyncio.Queue[str]:
        q: asyncio.Queue[str] = asyncio.Queue(maxsize=256)
        with self._lock:
            self._subscribers.add(q)
        return q

    def unsubscribe(self, q: asyncio.Queue[str]) -> None:
        with self._lock:
            self._subscribers.discard(q)

    def add_local_listener(self, cb: Callable[[str, dict[str, Any]], None]) -> None:
        with self._lock:
            self._local_listeners.append(cb)

    def publish(self, evt_name: str, data: dict[str, Any] | None = None) -> None:
        payload_dict = data or {}
        frame = Evt(evt=evt_name, data=payload_dict).model_dump_json()  # type: ignore[arg-type]

        with self._lock:
            loop = self._loop
            subs = list(self._subscribers)
            locals_copy = list(self._local_listeners)

        for cb in locals_copy:
            try:
                cb(evt_name, payload_dict)
            except Exception:
                pass

        if loop is not None and not loop.is_closed():
            for q in subs:
                try:
                    loop.call_soon_threadsafe(self._put_drop_oldest, q, frame)
                except RuntimeError:
                    pass

    @staticmethod
    def _put_drop_oldest(q: asyncio.Queue[str], frame: str) -> None:
        if q.full():
            try:
                q.get_nowait()
            except asyncio.QueueEmpty:
                pass
        try:
            q.put_nowait(frame)
        except asyncio.QueueFull:
            pass
