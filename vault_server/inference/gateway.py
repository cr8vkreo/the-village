"""The inference gateway: the ONLY door to the language model.

Every model call from any part of the Vault (Overseer, workers,
conversations) goes through `submit()`. The gateway enforces, in code:

  * At most 2 model requests running at once (HARD_MAX_CONCURRENT_INFERENCE).
    Exactly N worker loops pull from the queue, and a counter double-checks
    it, so the limit cannot be exceeded no matter what a prompt says.
  * A priority queue: owner/critical work jumps ahead of casual chat.
  * Pause and emergency stop controlled by the owner.
  * Failures are reported, never silently turned into "success".
"""
from __future__ import annotations

import asyncio
import collections
import itertools
import logging
import time
import uuid
from dataclasses import dataclass, field
from typing import Any, Awaitable, Callable

from ..config import HARD_MAX_CONCURRENT_INFERENCE, clamp_concurrency
from .ollama_client import OllamaError, OllamaUnavailable

log = logging.getLogger("vault.inference")


class InferenceStopped(RuntimeError):
    """The owner paused/stopped inference, so the job was not run."""


@dataclass(order=True)
class Job:
    priority: int
    seq: int
    id: str = field(compare=False)
    requester: str = field(compare=False)
    purpose: str = field(compare=False)
    model: str = field(compare=False)
    call: Callable[[], Awaitable[Any]] = field(compare=False)
    future: asyncio.Future = field(compare=False)
    submitted_at: float = field(compare=False, default_factory=time.time)
    started_at: float | None = field(compare=False, default=None)
    on_start: Callable[[], None] | None = field(compare=False, default=None)


class InferenceGateway:
    def __init__(self, max_concurrent: int = HARD_MAX_CONCURRENT_INFERENCE, job_timeout: float = 300):
        self.max_concurrent = clamp_concurrency(max_concurrent)
        self.job_timeout = job_timeout
        self._queue: asyncio.PriorityQueue[Job] = asyncio.PriorityQueue()
        self._seq = itertools.count()
        self._workers: list[asyncio.Task] = []
        self._active: dict[str, Job] = {}
        self.paused = False
        self._resume = asyncio.Event()
        self._resume.set()
        self.peak_active = 0
        self.completed = 0
        self.recent_waits: collections.deque = collections.deque(maxlen=30)   # seconds jobs waited in line
        self.recent_runs: collections.deque = collections.deque(maxlen=30)    # seconds jobs took to run
        self.failed = 0
        self.last_error: str | None = None
        self.last_error_at: float | None = None
        self.listeners: list[Callable[[dict], None]] = []

    # ---------- lifecycle ----------
    def start(self) -> None:
        if not self._workers:
            self._workers = [asyncio.create_task(self._worker(i), name=f"inference-slot-{i}")
                             for i in range(self.max_concurrent)]

    def set_slots(self, n: int) -> None:
        """Fewer (or more, up to the hard cap) AI requests at once. Slots already running a job finish it first."""
        n = clamp_concurrency(n)
        self.max_concurrent = n
        if self._workers and len(self._workers) < n:
            self._workers += [asyncio.create_task(self._worker(i), name=f"inference-slot-{i}")
                              for i in range(len(self._workers), n)]

    async def shutdown(self) -> None:
        self.stop_all("shutting down")
        for w in self._workers:
            w.cancel()
        await asyncio.gather(*self._workers, return_exceptions=True)
        self._workers = []

    # ---------- public API ----------
    def submit(self, call: Callable[[], Awaitable[Any]], *, priority: int, requester: str, purpose: str,
               model: str = "", on_start: Callable[[], None] | None = None) -> asyncio.Future:
        """Queue a model call. Returns a future with the result or the error."""
        loop = asyncio.get_running_loop()
        fut = loop.create_future()
        if self.paused:
            fut.set_exception(InferenceStopped("Inference is paused by the owner"))
            return fut
        job = Job(priority=priority, seq=next(self._seq), id=uuid.uuid4().hex[:10], requester=requester,
                  purpose=purpose, model=model, call=call, future=fut, on_start=on_start)
        self._queue.put_nowait(job)
        self._notify()
        return fut

    def pause(self) -> None:
        self.paused = True
        self._resume.clear()
        self._notify()

    def resume(self) -> None:
        self.paused = False
        self._resume.set()
        self._notify()

    def stop_all(self, reason: str = "emergency stop") -> int:
        """Pause and cancel everything waiting in the queue. Running calls finish but their results are discarded."""
        self.pause()
        cancelled = 0
        while not self._queue.empty():
            job = self._queue.get_nowait()
            if not job.future.done():
                job.future.set_exception(InferenceStopped(f"Cancelled: {reason}"))
            cancelled += 1
        for job in self._active.values():
            if not job.future.done():
                job.future.set_exception(InferenceStopped(f"Cancelled: {reason}"))
        self._notify()
        return cancelled

    @property
    def active_count(self) -> int:
        return len(self._active)

    def queued_more_important_than(self, priority: int) -> int:
        """How many waiting requests matter more than `priority` (lower number = more important)."""
        return sum(1 for j in list(self._queue._queue) if not j.future.done() and j.priority < priority)

    def stats(self) -> dict:
        now = time.time()
        return {
            "max_concurrent": self.max_concurrent,
            "hard_limit": HARD_MAX_CONCURRENT_INFERENCE,
            "paused": self.paused,
            "active": [{"id": j.id, "requester": j.requester, "purpose": j.purpose, "model": j.model,
                        "running_s": round(now - (j.started_at or now), 1)} for j in self._active.values()],
            "queued": self._queue.qsize(),
            "peak_active": self.peak_active,
            "completed": self.completed,
            "failed": self.failed,
            "last_error": self.last_error,
            "last_error_at": self.last_error_at,
            "avg_wait_s": round(sum(self.recent_waits) / len(self.recent_waits), 1) if self.recent_waits else 0.0,
            "max_wait_s": round(max(self.recent_waits), 1) if self.recent_waits else 0.0,
            "avg_run_s": round(sum(self.recent_runs) / len(self.recent_runs), 1) if self.recent_runs else 0.0,
            "oldest_waiting_s": round(max((now - j.submitted_at for j in list(self._queue._queue)
                                           if not j.future.done()), default=0.0), 1),
        }

    # ---------- internals ----------
    async def _worker(self, slot: int) -> None:
        while True:
            await self._resume.wait()
            if slot >= self.max_concurrent:      # the slot was switched off (set_slots): rest
                await asyncio.sleep(1.0)
                continue
            job = await self._queue.get()
            if job.future.done():  # cancelled while waiting
                continue
            if self.paused:
                job.future.set_exception(InferenceStopped("Inference is paused by the owner"))
                continue
            if len(self._active) >= self.max_concurrent:  # belt-and-braces; should be impossible
                log.error("Concurrency invariant violated; requeueing job %s", job.id)
                self._queue.put_nowait(job)
                await asyncio.sleep(0.05)
                continue
            job.started_at = time.time()
            self.recent_waits.append(job.started_at - job.submitted_at)
            self._active[job.id] = job
            if job.on_start:
                try:
                    job.on_start()
                except Exception:
                    log.exception("on_start callback failed")
            self.peak_active = max(self.peak_active, len(self._active))
            self._notify()
            try:
                result = await asyncio.wait_for(job.call(), timeout=self.job_timeout)
                if not job.future.done():
                    job.future.set_result(result)
                self.completed += 1
                self.recent_runs.append(time.time() - job.started_at)
            except Exception as exc:  # report, never swallow
                self.failed += 1
                if isinstance(exc, asyncio.TimeoutError):
                    exc = OllamaError(f"Model request timed out after {self.job_timeout}s")
                self.last_error = f"{type(exc).__name__}: {exc}"
                self.last_error_at = time.time()
                if not isinstance(exc, (OllamaUnavailable, OllamaError, InferenceStopped)):
                    log.exception("Unexpected inference failure")
                if not job.future.done():
                    job.future.set_exception(exc)
            finally:
                self._active.pop(job.id, None)
                self._notify()

    def _notify(self) -> None:
        if not self.listeners:
            return
        snapshot = self.stats()
        for fn in self.listeners:
            try:
                fn(snapshot)
            except Exception:
                log.exception("inference listener failed")
