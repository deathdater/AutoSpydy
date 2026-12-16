"""Thread-safe EventBus and dedicated background AsyncRuntime for Tkinter + asyncio."""

from __future__ import annotations

import asyncio
import concurrent.futures
import logging
import queue
import threading
from dataclasses import dataclass, field
from typing import Any, Callable, Coroutine, TypeVar

from autospydy.core.contracts import utc_now_iso

LOGGER = logging.getLogger("autospydy.events")
T = TypeVar("T")


@dataclass(frozen=True)
class AppEvent:
    topic: str
    payload: dict[str, Any] = field(default_factory=dict)
    source: str = "system"
    execution_id: str | None = None
    timestamp: str = field(default_factory=utc_now_iso)


class EventBus:
    """Pub/sub event bus bridging background workers to Tkinter's main event loop."""

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._direct: dict[str, list[Callable[[AppEvent], None]]] = {}
        self._gui: dict[str, list[Callable[[AppEvent], None]]] = {}
        self._gui_queue: queue.Queue[AppEvent] = queue.Queue()

    def subscribe(
        self, topic: str, callback: Callable[[AppEvent], None], gui_thread: bool = True
    ) -> None:
        with self._lock:
            target = self._gui if gui_thread else self._direct
            target.setdefault(topic, []).append(callback)

    def publish(
        self,
        topic: str,
        payload: dict[str, Any] | None = None,
        source: str = "system",
        execution_id: str | None = None,
    ) -> AppEvent:
        ev = AppEvent(
            topic=topic,
            payload=payload or {},
            source=source,
            execution_id=execution_id,
        )
        with self._lock:
            listeners = list(self._direct.get(topic, [])) + list(self._direct.get("*", []))
        for cb in listeners:
            try:
                cb(ev)
            except Exception as exc:
                LOGGER.debug("Direct event listener failed: %s", exc)
        self._gui_queue.put(ev)
        return ev

    def drain_gui_queue(self, max_events: int = 100) -> int:
        processed = 0
        while processed < max_events:
            try:
                ev = self._gui_queue.get_nowait()
            except queue.Empty:
                break
            processed += 1
            with self._lock:
                listeners = list(self._gui.get(ev.topic, [])) + list(self._gui.get("*", []))
            for cb in listeners:
                try:
                    cb(ev)
                except Exception as exc:
                    LOGGER.debug("GUI event listener failed: %s", exc)
        return processed


class AsyncRuntime:
    """Dedicated background asyncio event loop thread for Playwright, HTTP, and agents."""

    def __init__(self) -> None:
        self._loop: asyncio.AbstractEventLoop | None = None
        self._thread: threading.Thread | None = None
        self._ready = threading.Event()
        self._started = False

    def start(self) -> None:
        if self._started:
            return
        self._started = True
        self._thread = threading.Thread(
            target=self._run, name="AutoSpydy-AsyncRuntime", daemon=True
        )
        self._thread.start()
        self._ready.wait(timeout=5.0)

    def _run(self) -> None:
        self._loop = asyncio.new_event_loop()
        asyncio.set_event_loop(self._loop)
        self._ready.set()
        try:
            self._loop.run_forever()
        finally:
            pending = asyncio.all_tasks(self._loop)
            for t in pending:
                t.cancel()
            if pending:
                self._loop.run_until_complete(asyncio.gather(*pending, return_exceptions=True))
            self._loop.close()

    @property
    def loop(self) -> asyncio.AbstractEventLoop:
        if not self._started:
            self.start()
        assert self._loop is not None
        return self._loop

    def submit(self, coro: Coroutine[Any, Any, T]) -> concurrent.futures.Future[T]:
        return asyncio.run_coroutine_threadsafe(coro, self.loop)

    def run_sync(self, coro: Coroutine[Any, Any, T], timeout: float = 60.0) -> T:
        return self.submit(coro).result(timeout=timeout)

    def stop(self) -> None:
        if not self._started or self._loop is None:
            return
        try:
            self._loop.call_soon_threadsafe(self._loop.stop)
            if self._thread and self._thread.is_alive():
                self._thread.join(timeout=5.0)
        finally:
            self._started = False
