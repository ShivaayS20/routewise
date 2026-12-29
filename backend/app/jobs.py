"""Run planning in the background, one plan at a time, and keep the latest results in memory."""

import logging
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import UTC, datetime
from enum import StrEnum
from threading import Event, Lock
from uuid import uuid4

from app.planner import InvalidPlanError
from app.routing.geometry import RoutePathError

logger = logging.getLogger(__name__)

MAX_STORED = 50
MAX_WAITING = 10

Report = Callable[[float], None]


class JobStatus(StrEnum):
    QUEUED = "queued"
    RUNNING = "running"
    FINISHED = "finished"
    FAILED = "failed"
    CANCELLED = "cancelled"


_UNFINISHED = (JobStatus.QUEUED, JobStatus.RUNNING)


class TooManyJobsError(RuntimeError):
    pass


class _CancelledError(Exception):
    pass


@dataclass(slots=True)
class Job[Request, Result]:
    """`progress` runs from 0 to 1. `result` is set once finished, and `error` if it failed."""

    request: Request
    id: str = field(default_factory=lambda: uuid4().hex)
    created_at: datetime = field(default_factory=lambda: datetime.now(UTC))
    status: JobStatus = JobStatus.QUEUED
    progress: float = 0.0
    error: str | None = None
    result: Result | None = None
    cancelled: Event = field(default_factory=Event)


class JobRunner[Request, Result]:
    """`work` turns a request into a result, reporting its progress as it goes.

    Reporting progress is also where a cancelled job stops.
    """

    def __init__(self, work: Callable[[Request, Report], Result]) -> None:
        self._work = work
        self._jobs: dict[str, Job[Request, Result]] = {}
        self._lock = Lock()
        # Planning is pure Python, so running several at once would only slow each one down.
        self._pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="planning")

    def submit(self, request: Request) -> Job[Request, Result]:
        job: Job[Request, Result] = Job(request)
        with self._lock:
            waiting = sum(known.status in _UNFINISHED for known in self._jobs.values())
            if waiting >= MAX_WAITING:
                raise TooManyJobsError
            finished = [key for key, known in self._jobs.items() if known.status not in _UNFINISHED]
            for key in finished[: max(0, len(self._jobs) + 1 - MAX_STORED)]:
                del self._jobs[key]
            self._jobs[job.id] = job
        self._pool.submit(self._run, job)
        return job

    def find(self, job_id: str) -> Job[Request, Result] | None:
        with self._lock:
            return self._jobs.get(job_id)

    def cancel(self, job: Job[Request, Result]) -> None:
        """Stop a job at its next progress report. A job that has ended stays as it is."""
        with self._lock:
            job.cancelled.set()
            if job.status is JobStatus.QUEUED:
                job.status = JobStatus.CANCELLED

    def shut_down(self) -> None:
        with self._lock:
            for job in self._jobs.values():
                job.cancelled.set()
        self._pool.shutdown(wait=True, cancel_futures=True)

    def _run(self, job: Job[Request, Result]) -> None:
        with self._lock:
            if job.status is not JobStatus.QUEUED:
                return
            job.status = JobStatus.RUNNING

        def report(progress: float) -> None:
            if job.cancelled.is_set():
                raise _CancelledError
            job.progress = progress

        try:
            result = self._work(job.request, report)
        except _CancelledError:
            job.status = JobStatus.CANCELLED
        except (InvalidPlanError, RoutePathError) as error:
            logger.error("%s", error)
            self._fail(
                job, "The planner produced a plan that failed validation, so it was discarded."
            )
        except Exception:
            logger.exception("planning failed")
            self._fail(job, "Something went wrong while planning. The server log has the details.")
        else:
            # The status is set last, so that a finished job always has its result.
            job.result = result
            job.progress = 1.0
            job.status = JobStatus.FINISHED

    def _fail(self, job: Job[Request, Result], message: str) -> None:
        job.error = message
        job.status = JobStatus.FAILED
