"""Job management for long-running API operations.

Runs and gate checks are synchronous in the engine; the API executes them in
worker threads and exposes status + progress events. Progress events emitted by
the orchestrator (``on_event`` callbacks) are recorded per job and broadcast to
websocket subscribers.
"""
from __future__ import annotations

import queue
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from typing import Any, Callable

from ..core.errors import CancelledError
from ..core.models import utc_now_iso


@dataclass
class Job:
    job_id: str
    kind: str  # "run" | "gate" | "import" | "determinism" | "matrix"
    status: str  # queued | running | cancelling | cancelled | succeeded | failed
    created_at: str = field(default_factory=utc_now_iso)
    started_at: str | None = None
    finished_at: str | None = None
    params: dict[str, Any] = field(default_factory=dict)
    events: list[dict[str, Any]] = field(default_factory=list)
    result: dict[str, Any] | None = None
    error: str | None = None
    cancel_event: threading.Event = field(default_factory=threading.Event)
    """Cooperative cancellation flag. Long-running work checks
    :meth:`JobManager.is_cancelled` at step boundaries and raises
    :class:`~continuitylab.core.errors.CancelledError` when set."""

    def to_dict(self, include_events: bool = False) -> dict[str, Any]:
        data = {
            "job_id": self.job_id,
            "kind": self.kind,
            "status": self.status,
            "created_at": self.created_at,
            "started_at": self.started_at,
            "finished_at": self.finished_at,
            "params": self.params,
            "result": self.result,
            "error": self.error,
        }
        if include_events:
            data["events"] = self.events
        return data


_FINISHED_STATUSES = ("succeeded", "failed", "cancelled")


class JobManager:
    """Bounded thread pool with per-job event recording and broadcast.

    Cancellation is cooperative: :meth:`request_cancel` sets the job's cancel
    event; running work observes it at step boundaries (run scenarios check
    between actions, matrix runs between cells) and raises
    :class:`~continuitylab.core.errors.CancelledError`. Queued jobs that have
    not started are cancelled immediately. A cancelled job is recorded
    honestly — its status is ``cancelled`` and any persisted run carries the
    ``cancelled`` verdict, never a pass.
    """

    def __init__(self, max_workers: int = 2) -> None:
        self._jobs: dict[str, Job] = {}
        self._order: list[str] = []
        # RLock: request_cancel broadcasts while holding the lock, and
        # _broadcast re-acquires it on the same thread. All critical sections
        # are short and non-blocking (put_nowait only), so reentrancy is safe.
        self._lock = threading.RLock()
        self._max_workers = max_workers
        self._executor = ThreadPoolExecutor(max_workers=max_workers)
        self._subscribers: list[queue.Queue] = []
        self._running: set[threading.Thread] = set()
        self._futures: dict[str, Any] = {}

    @property
    def max_workers(self) -> int:
        """The executor's worker bound (reused by matrix concurrency)."""
        return self._max_workers

    # -- job lifecycle --------------------------------------------------------

    def submit(self, kind: str, fn: Callable[[Job], Any], params: dict[str, Any]) -> Job:
        job = Job(job_id=f"job-{uuid.uuid4().hex[:12]}", kind=kind, status="queued", params=params)
        with self._lock:
            self._jobs[job.job_id] = job
            self._order.append(job.job_id)

        def _run() -> None:
            me = threading.current_thread()
            with self._lock:
                self._running.add(me)
            try:
                # Cancelled while queued: never start, record honestly.
                if job.cancel_event.is_set():
                    job.status = "cancelled"
                    job.finished_at = utc_now_iso()
                    self._broadcast(
                        {"type": "job_status", "job_id": job.job_id, "status": "cancelled",
                         "error": None}
                    )
                    return
                job.status = "running"
                job.started_at = utc_now_iso()
                self._broadcast({"type": "job_status", "job_id": job.job_id, "status": "running"})
                try:
                    result = fn(job)
                    job.result = result
                    job.status = "succeeded"
                except CancelledError as exc:
                    job.status = "cancelled"
                    job.error = str(exc)
                except Exception as exc:  # noqa: BLE001 - surfaced to the client
                    job.error = f"{type(exc).__name__}: {exc}"
                    job.status = "failed"
                finally:
                    job.finished_at = utc_now_iso()
                    self._broadcast(
                        {"type": "job_status", "job_id": job.job_id, "status": job.status,
                         "error": job.error}
                    )
            finally:
                with self._lock:
                    self._running.discard(me)

        future = self._executor.submit(_run)
        with self._lock:
            self._futures[job.job_id] = future
        return job

    def get(self, job_id: str) -> Job | None:
        with self._lock:
            return self._jobs.get(job_id)

    def list(self, limit: int = 50) -> list[Job]:
        with self._lock:
            ids = self._order[-limit:]
            return [self._jobs[i] for i in ids if i in self._jobs]

    # -- cancellation ------------------------------------------------------------

    def is_cancelled(self, job: Job) -> bool:
        """True when cancellation has been requested for ``job``.

        Passed to long-running work as a cooperative ``cancel_check``.
        """
        return job.cancel_event.is_set()

    def request_cancel(self, job_id: str) -> str:
        """Request cancellation of a job.

        Returns ``"cancelled"`` (queued job, cancelled immediately),
        ``"cancelling"`` (running job; it will stop at its next step
        boundary), ``"finished"`` (job already reached a terminal status) or
        ``None`` (unknown job id).
        """
        with self._lock:
            job = self._jobs.get(job_id)
            if job is None:
                return None
            if job.status in _FINISHED_STATUSES:
                return "finished"
            if job.status == "queued":
                job.cancel_event.set()
                future = self._futures.get(job_id)
                if future is not None:
                    future.cancel()  # best effort; _run also checks the event
                job.status = "cancelled"
                job.finished_at = utc_now_iso()
                self._broadcast(
                    {"type": "job_status", "job_id": job.job_id, "status": "cancelled",
                     "error": None}
                )
                return "cancelled"
            # running (or already cancelling)
            job.cancel_event.set()
            if job.status == "running":
                job.status = "cancelling"
                self._broadcast(
                    {"type": "job_status", "job_id": job.job_id, "status": "cancelling",
                     "error": None}
                )
            return "cancelling"

    def emit(self, job: Job, event: str, data: dict[str, Any]) -> None:
        """Record + broadcast an orchestrator progress event for a job."""
        payload = {"type": "event", "job_id": job.job_id, "event": event, "data": data}
        with self._lock:
            job.events.append(payload)
        self._broadcast(payload)

    # -- websocket broadcast ---------------------------------------------------

    def subscribe(self) -> queue.Queue:
        q: queue.Queue = queue.Queue(maxsize=256)
        with self._lock:
            self._subscribers.append(q)
        return q

    def unsubscribe(self, q: queue.Queue) -> None:
        with self._lock:
            if q in self._subscribers:
                self._subscribers.remove(q)

    def _broadcast(self, payload: dict[str, Any]) -> None:
        with self._lock:
            subscribers = list(self._subscribers)
        for q in subscribers:
            try:
                q.put_nowait(payload)
            except queue.Full:
                # Drop for slow consumers; the client can refetch job state.
                pass

    def shutdown(self, timeout: float = 10.0) -> None:
        """Stop accepting work, cancel queued jobs and wait (bounded) for
        running ones so their adapter sessions are closed cleanly instead of
        being orphaned by process exit (SECURITY.md §4.4)."""
        self._executor.shutdown(wait=False, cancel_futures=True)
        deadline = time.monotonic() + timeout
        while True:
            with self._lock:
                running = [t for t in self._running if t.is_alive()]
            if not running or time.monotonic() >= deadline:
                return
            for thread in running:
                thread.join(timeout=max(0.0, deadline - time.monotonic()))