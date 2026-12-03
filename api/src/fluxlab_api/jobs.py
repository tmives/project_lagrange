"""Long-running jobs: work that takes minutes, with progress and cancel.

A request that takes seconds is answered in place (and stops if the client
goes away). A layout search takes minutes, so it runs as a job: the client
starts it, gets an id back at once, follows its progress and may cancel it.

A job is the one thing the server keeps between requests. It is not a
session: the request that started the job carried everything the job needs,
the job is gone when the server stops, and a finished job is only kept so
that its result can be fetched. Nothing else depends on it.

Jobs run in threads of the server process, at most `max_running` at a time;
the others wait their turn. The work of a job decides where its computation
runs (the layout search starts its own worker processes).
"""

from __future__ import annotations

import threading
import time
import uuid
from collections.abc import Callable
from typing import Any, Literal

JobState = Literal["queued", "running", "done", "failed", "cancelled"]
FINISHED: tuple[JobState, ...] = ("done", "failed", "cancelled")

_POLL_SECONDS = 0.05


class JobCancelled(Exception):
    """Raised by the work of a job to say that it stopped because it was asked to."""


class JobFailed(Exception):
    """Raised by the work of a job with a message for the user."""


class Job:
    """One job. Fields are read through `JobRegistry.snapshot`, which takes the lock."""

    def __init__(self, kind: str) -> None:
        self.id = uuid.uuid4().hex
        self.kind = kind
        self.state: JobState = "queued"
        self.progress: Any = None
        self.result: Any = None
        self.error: str | None = None
        self.version = 0  # grows with every change, so that a follower can tell when to look
        self.created = time.monotonic()
        self.started: float | None = None
        self.finished: float | None = None
        self._stop = threading.Event()

    def should_stop(self) -> bool:
        return self._stop.is_set()

    @property
    def elapsed(self) -> float:
        """Seconds the job has run, or ran."""
        if self.started is None:
            return 0.0
        return (self.finished if self.finished is not None else time.monotonic()) - self.started


class JobRegistry:
    """The jobs of one server process."""

    def __init__(self, max_running: int = 1, keep_finished: int = 8) -> None:
        self.keep_finished = keep_finished
        self._lock = threading.Lock()
        self._slots = threading.BoundedSemaphore(max_running)
        self._jobs: dict[str, Job] = {}

    def submit(self, kind: str, work: Callable[[Job, Callable[[Any], None]], Any]) -> Job:
        """Start `work(job, report)` as a job. `work` returns the job's
        result, calls `report(progress)` as it goes, polls
        `job.should_stop()`, and raises `JobCancelled` when it stops for
        that, or `JobFailed` with a message."""
        job = Job(kind)
        with self._lock:
            self._jobs[job.id] = job
        threading.Thread(target=self._run, args=(job, work), name=f"job-{job.id[:8]}", daemon=True).start()
        return job

    def _run(self, job: Job, work: Callable[[Job, Callable[[Any], None]], Any]) -> None:
        while not self._slots.acquire(timeout=_POLL_SECONDS):
            if job.should_stop():
                self._finish(job, "cancelled")
                return
        try:
            if job.should_stop():
                self._finish(job, "cancelled")
                return
            with self._lock:
                job.state, job.started = "running", time.monotonic()
                job.version += 1

            def report(progress: Any) -> None:
                with self._lock:
                    job.progress = progress
                    job.version += 1

            try:
                result = work(job, report)
            except JobCancelled:
                self._finish(job, "cancelled")
            except JobFailed as e:
                self._finish(job, "failed", error=str(e))
            except Exception as e:  # noqa: BLE001 - a job must end in a state, whatever went wrong
                self._finish(job, "failed", error=f"{type(e).__name__}: {e}")
            else:
                self._finish(job, "done", result=result)
        finally:
            self._slots.release()

    def _finish(self, job: Job, state: JobState, result: Any = None, error: str | None = None) -> None:
        with self._lock:
            job.state, job.result, job.error = state, result, error
            job.finished = time.monotonic()
            if job.started is None:
                job.started = job.finished
            job.version += 1
            finished = sorted((j for j in self._jobs.values() if j.state in FINISHED),
                              key=lambda j: j.finished or 0.0)
            for old in finished[:max(len(finished) - self.keep_finished, 0)]:
                del self._jobs[old.id]

    def get(self, job_id: str) -> Job | None:
        with self._lock:
            return self._jobs.get(job_id)

    def jobs(self) -> list[Job]:
        """All jobs, oldest first."""
        with self._lock:
            return sorted(self._jobs.values(), key=lambda j: j.created)

    def snapshot(self, job: Job) -> dict[str, Any]:
        """The job's fields at one moment."""
        with self._lock:
            return {"id": job.id, "kind": job.kind, "state": job.state, "progress": job.progress,
                    "result": job.result, "error": job.error, "version": job.version, "elapsed": job.elapsed}

    def cancel(self, job_id: str) -> Job | None:
        """Ask a job to stop. It ends as "cancelled" once its work notices; a finished job is left as it is."""
        job = self.get(job_id)
        if job is not None:
            job._stop.set()
        return job

    def remove(self, job_id: str) -> None:
        """Forget a finished job."""
        with self._lock:
            job = self._jobs.get(job_id)
            if job is not None and job.state in FINISHED:
                del self._jobs[job_id]

    def cancel_all(self) -> None:
        for job in self.jobs():
            job._stop.set()
