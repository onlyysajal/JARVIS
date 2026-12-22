"""In-memory prioritized task queue for independent command execution."""

from __future__ import annotations

import heapq
import threading
import time
import uuid
from collections import deque
from concurrent.futures import Future
from typing import Callable


class PriorityTaskQueue:
    CRITICAL = 0
    HIGH = 1
    NORMAL = 2
    LOW = 3

    def __init__(self, workers: int = 2):
        self._workers = max(1, workers)
        self._heap: list[tuple[int, float, str, Callable[[], object]]] = []
        self._lock = threading.RLock()
        self._wake = threading.Condition(self._lock)
        self._running = False
        self._threads: list[threading.Thread] = []
        self._futures: dict[str, Future] = {}
        self._history: deque[dict] = deque(maxlen=200)

    def start(self) -> None:
        with self._lock:
            if self._running:
                return
            self._running = True
            for index in range(self._workers):
                thread = threading.Thread(
                    target=self._worker,
                    name=f"jarvis-task-{index}",
                    daemon=True,
                )
                thread.start()
                self._threads.append(thread)

    def stop(self) -> None:
        with self._lock:
            self._running = False
            self._wake.notify_all()

    def submit(self, name: str, function: Callable[[], object], priority: int = NORMAL) -> Future:
        priority = min(self.LOW, max(self.CRITICAL, int(priority)))
        future = Future()
        task_id = str(uuid.uuid4())
        with self._lock:
            heapq.heappush(self._heap, (priority, time.monotonic(), task_id, function))
            self._futures[task_id] = future
            self._wake.notify()
        future._jarvis_task_id = task_id
        future._jarvis_task_name = str(name)
        return future

    def _worker(self) -> None:
        while True:
            with self._lock:
                while self._running and not self._heap:
                    self._wake.wait()
                if not self._running:
                    return
                priority, created, task_id, function = heapq.heappop(self._heap)
                future = self._futures.get(task_id)
                name = getattr(future, "_jarvis_task_name", task_id)

            if future is None:
                continue
            started = time.monotonic()
            try:
                result = function()
                future.set_result(result)
            except BaseException as exc:
                future.set_exception(exc)
                result = f"{type(exc).__name__}: {exc}"
            finally:
                completed = time.monotonic()
                with self._lock:
                    self._futures.pop(task_id, None)
                    self._history.append({
                        "id": task_id,
                        "name": name,
                        "priority": priority,
                        "queued_seconds": round(started - created, 3),
                        "duration_seconds": round(completed - started, 3),
                        "result": str(result)[:500],
                    })

    def status(self) -> dict:
        with self._lock:
            return {
                "running": self._running,
                "queued": len(self._heap),
                "active": len(self._futures) - len(self._heap),
                "history": list(self._history)[-20:],
            }
