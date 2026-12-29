"""One heavy report at a time, sharing one load of the event store.

Every report endpoint reads the WHOLE event store into memory (``reporting.unified_rows``).
That is gigabytes on a long-lived install, and the dashboard's Reports tab asks for three
reports at once. On 2026-12-29 those, plus a logs query, ran side by side in the default
thread pool: the engine passed 17 GB, stopped answering its health check and was killed.

So report work runs on ONE dedicated worker thread:

* memory holds at most one copy of the store, however many requests arrive;
* requests that queue behind each other reuse that copy (for at most ``max_age_s``), and it
  is dropped as soon as the queue is empty, so an idle engine keeps none of it;
* waiting requests hold no thread, so ``/metrics`` and health checks keep the default pool;
* the queue is bounded, and a full one is refused (``ReportsBusy``) instead of piling up.

A report that reused a load may therefore miss calls recorded in the last ``max_age_s``
seconds. Without a queue every request loads afresh.
"""
from __future__ import annotations

import asyncio
import threading
import time
from concurrent.futures import ThreadPoolExecutor

MAX_PENDING = 32
MAX_AGE_S = 60.0


class ReportsBusy(Exception):
    """The report queue is full."""


class ReportRunner:
    def __init__(self, max_pending: int = MAX_PENDING, max_age_s: float = MAX_AGE_S,
                 clock=time.monotonic):
        self._max_pending = max_pending
        self._max_age_s = max_age_s
        self._clock = clock
        self._pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="report")
        self._lock = threading.Lock()
        self._pending = 0
        self._loaded = None          # (loaded_at, value); guarded by _lock

    def rows(self, load):
        """``load()``, or the copy a request just ahead in the queue already made.

        Only call this from inside ``run``: the single worker is what makes it safe.
        """
        with self._lock:
            held = self._loaded
            if held and self._clock() - held[0] < self._max_age_s:
                return held[1]
            self._loaded = None
        held = None                  # free the stale copy BEFORE building the new one
        value = load()
        with self._lock:
            self._loaded = (self._clock(), value)
        return value

    async def run(self, work):
        """``work()`` on the report worker, after whatever is already queued."""
        with self._lock:
            if self._pending >= self._max_pending:
                raise ReportsBusy()
            self._pending += 1
        try:
            future = self._pool.submit(work)
        except BaseException:
            self._done(None)
            raise
        # A done callback, not a `finally` in the job: it also fires for a queued job that
        # was cancelled before it ever started.
        future.add_done_callback(self._done)
        return await asyncio.wrap_future(future)

    def _done(self, _future):
        with self._lock:
            self._pending -= 1
            if self._pending == 0:
                self._loaded = None
