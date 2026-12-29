from collections.abc import Callable, Iterator
from threading import Event
from time import monotonic, sleep

import pytest

from app import jobs
from app.domain.plan_validation import Violation, ViolationCode
from app.jobs import Job, JobRunner, JobStatus, Report, TooManyJobsError
from app.planner import Algorithm, InvalidPlanError

SECRET = Violation(ViolationCode.EMPTY_ROUTE, "secret detail")


def wait_for(condition: Callable[[], bool]) -> None:
    limit = monotonic() + 10
    while not condition():
        assert monotonic() < limit, "timed out"
        sleep(0.002)


def ended(job: Job[str, str]) -> bool:
    return job.status not in (JobStatus.QUEUED, JobStatus.RUNNING)


class Work:
    """Reports progress in a loop until released, unless asked to fail or to finish at once."""

    def __init__(self) -> None:
        self.release = Event()
        self.done: list[str] = []

    def __call__(self, request: str, report: Report) -> str:
        if request == "invalid":
            raise InvalidPlanError(Algorithm.NEAREST_FEASIBLE, [SECRET])
        if request == "broken":
            raise RuntimeError("secret detail")
        while request == "slow" and not self.release.is_set():
            report(0.5)
            sleep(0.002)
        self.done.append(request)
        return request.upper()


@pytest.fixture
def work() -> Work:
    return Work()


@pytest.fixture
def runner(work: Work) -> Iterator[JobRunner[str, str]]:
    runner = JobRunner(work)
    yield runner
    runner.shut_down()


def test_job_reports_progress_then_its_result(work: Work, runner: JobRunner[str, str]) -> None:
    job = runner.submit("slow")
    wait_for(lambda: job.progress == 0.5)
    assert (job.status, job.result) == (JobStatus.RUNNING, None)
    work.release.set()
    wait_for(lambda: ended(job))
    assert (job.status, job.progress, job.result) == (JobStatus.FINISHED, 1, "SLOW")
    assert runner.find(job.id) is job
    assert runner.find("unknown") is None


def test_cancelling_stops_running_and_waiting_jobs(work: Work, runner: JobRunner[str, str]) -> None:
    running, waiting, last = (runner.submit(name) for name in ("slow", "waiting", "last"))
    wait_for(lambda: running.status is JobStatus.RUNNING)
    runner.cancel(waiting)
    assert waiting.status is JobStatus.CANCELLED
    runner.cancel(running)
    wait_for(lambda: ended(last))
    assert running.status is waiting.status is JobStatus.CANCELLED
    assert running.result is None
    assert work.done == ["last"]
    runner.cancel(last)
    assert (last.status, last.result) == (JobStatus.FINISHED, "LAST")


@pytest.mark.parametrize(
    ("request_name", "message"), [("invalid", "failed validation"), ("broken", "went wrong")]
)
def test_failure_is_explained_without_internal_details(
    runner: JobRunner[str, str], request_name: str, message: str
) -> None:
    job = runner.submit(request_name)
    wait_for(lambda: ended(job))
    assert (job.status, job.result) == (JobStatus.FAILED, None)
    assert job.error
    assert message in job.error
    assert "secret" not in job.error
    after = runner.submit("next")
    wait_for(lambda: ended(after))
    assert after.result == "NEXT"


def test_waiting_and_stored_jobs_are_limited(
    work: Work, runner: JobRunner[str, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(jobs, "MAX_WAITING", 2)
    monkeypatch.setattr(jobs, "MAX_STORED", 3)
    first, second = runner.submit("slow"), runner.submit("b")
    with pytest.raises(TooManyJobsError):
        runner.submit("c")
    work.release.set()
    wait_for(lambda: ended(second))
    later = []
    for name in ("d", "e"):
        later.append(runner.submit(name))
        wait_for(lambda: ended(later[-1]))
    assert runner.find(first.id) is None
    assert all(runner.find(job.id) is job for job in (second, *later))


def test_shutting_down_stops_a_long_job(work: Work) -> None:
    runner = JobRunner(work)
    job = runner.submit("slow")
    wait_for(lambda: job.status is JobStatus.RUNNING)
    runner.shut_down()
    assert job.status is JobStatus.CANCELLED
