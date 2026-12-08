"""The GPU worker: one thread owns every model call (invariant 7); async code only submits jobs."""

import itertools
import logging
import queue
import threading
from collections.abc import Callable

log = logging.getLogger(__name__)

_STOP = -1
GENERATE = 0  # Laya scoring (step 2) goes in below this, at a larger number

Job = Callable[[], None]


class QueueFull(Exception):
    pass


class GpuWorker:
    def __init__(self, max_waiting: int = 4) -> None:
        self.max_waiting = max_waiting
        self._q: queue.PriorityQueue[tuple[int, int, Job | None]] = queue.PriorityQueue()
        self._seq = itertools.count()  # FIFO within a priority
        self._waiting = 0
        self._lock = threading.Lock()
        self._thread = threading.Thread(target=self._run, name="gpu-worker", daemon=True)

    def start(self) -> None:
        self._thread.start()

    def submit_generation(self, job: Job) -> None:
        """Queue a generation; raises QueueFull when max_waiting are already waiting."""
        with self._lock:
            if self._waiting >= self.max_waiting:
                raise QueueFull
            self._waiting += 1

        def run() -> None:
            with self._lock:
                self._waiting -= 1
            job()

        self._q.put((GENERATE, next(self._seq), run))

    def stop(self, timeout: float = 5.0) -> None:
        """Finish the current job, drop waiting ones, and end the thread."""
        self._q.put((_STOP, next(self._seq), None))
        self._thread.join(timeout)

    def _run(self) -> None:
        while True:
            _, _, job = self._q.get()
            if job is None:
                return
            try:
                job()
            except Exception:
                log.exception("gpu job failed")
