"""Run jobs in submit order, at most limit() at a time (todo D2).

The pool behind it is as big as the largest value the admin may set; limit() is read when a
job may start, so a new value holds for the next job and a job that runs is never cut.
A job that waits sits in a queue here, not in a pool thread.
"""
import logging
import threading
from collections import deque
from concurrent.futures import Future, ThreadPoolExecutor
from typing import Callable

logger = logging.getLogger(__name__)


class FifoSlots:
    def __init__(self, executor: ThreadPoolExecutor, limit: Callable[[], int]):
        self._executor = executor
        self._limit = limit
        self._lock = threading.Lock()
        self._waiting: deque = deque()
        self._running = 0

    def submit(self, fn, *args) -> Future:
        future: Future = Future()
        with self._lock:
            self._waiting.append((future, fn, args))
            self._start_what_fits()
        return future

    def changed(self) -> None:
        """The admin saved another limit: waiting jobs look at it again."""
        with self._lock:
            self._start_what_fits()

    def _start_what_fits(self) -> None:  # the lock is held
        if not self._waiting:  # nothing to start: no need to read the limit
            return
        try:
            limit = self._limit()
        except Exception:  # a job must not be lost because the setting could not be read
            logger.exception("slot limit unreadable; one job at a time")
            limit = 1
        while self._waiting and self._running < limit:
            future, fn, args = self._waiting.popleft()
            self._running += 1
            self._executor.submit(self._run, future, fn, args)

    def _run(self, future: Future, fn, args) -> None:
        try:
            future.set_result(fn(*args))
        except BaseException as exc:
            future.set_exception(exc)
        finally:
            with self._lock:
                self._running -= 1
                self._start_what_fits()
