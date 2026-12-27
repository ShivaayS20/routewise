from dataclasses import replace

import pytest

from app.benchmarks import report
from app.benchmarks.comparison import OrToolsReport
from app.benchmarks.report import (
    BestKnown,
    BestKnownResult,
    Gap,
    ResultMismatchError,
    Run,
    gap,
    load_saved_results,
    recheck,
    render_report,
)
from app.benchmarks.runner import INSTANCE_DIR, BenchmarkReport, BenchmarkRun
from app.domain.models import ObjectiveMode, PlanStatus
from app.planner import Algorithm

Saved = tuple[BenchmarkReport, OrToolsReport, BestKnown]


@pytest.fixture(scope="module")
def saved() -> Saved:
    return load_saved_results()


@pytest.fixture
def run(saved: Saved) -> BenchmarkRun:
    """The full improvement result for C101."""
    return next(
        run for run in saved[0].runs if run.algorithm is Algorithm.CLARKE_WRIGHT_LOCAL_SEARCH
    )


def with_result(run: BenchmarkRun, vehicles: int, distance: float) -> BenchmarkRun:
    return replace(run, objective=replace(run.objective, vehicles_used=vehicles, distance=distance))


def all_runs(saved: Saved) -> list[Run]:
    return [*saved[0].runs, *saved[1].runs]


def test_every_saved_figure_follows_from_its_routes(saved: Saved) -> None:
    for run in all_runs(saved):
        recheck(run, INSTANCE_DIR / f"{run.instance}.txt")


def test_changed_results_are_detected(run: BenchmarkRun) -> None:
    path = INSTANCE_DIR / "C101.txt"
    objective = run.objective
    first, *others = run.routes
    altered = [
        with_result(run, objective.vehicles_used - 1, objective.distance),
        with_result(run, objective.vehicles_used, objective.distance - 0.01),
        replace(run, objective=replace(objective, duration=objective.duration + 1)),
        replace(run, status=PlanStatus.OPTIMAL),
        replace(run, routes=(first[1:], *others)),
        replace(run, routes=(first, first, *others)),
        replace(run, routes=(first[::-1], *others)),
        replace(run, instance_sha256="0"),
    ]
    for changed in altered:
        with pytest.raises(ResultMismatchError, match="C101"):
            recheck(changed, path)


def test_distance_gap_needs_the_same_number_of_vehicles(run: BenchmarkRun, saved: Saved) -> None:
    best_known = replace(saved[2], results={"C101": BestKnownResult(10, 200)})
    assert gap(with_result(run, 10, 210), best_known) == Gap(0, 5)
    assert gap(with_result(run, 10, 200.004), best_known) == Gap(0, 0)
    # Shorter, but with more vehicles, so not better.
    assert gap(with_result(run, 12, 150), best_known) == Gap(2, None)
    assert gap(with_result(run, 9, 250), best_known) == Gap(-1, None)


def test_no_gap_without_a_full_plan_or_a_matching_goal(run: BenchmarkRun, saved: Saved) -> None:
    failed = replace(run, status=PlanStatus.NO_FEASIBLE_SOLUTION)
    assert gap(failed, saved[2]) is None
    other_goal = replace(saved[2], objective_mode=ObjectiveMode.OPERATIONAL_DISTANCE)
    with pytest.raises(ValueError, match="different objective"):
        gap(run, other_goal)


def test_no_saved_result_beats_the_best_known(saved: Saved) -> None:
    """A better result is possible in principle, but more likely means the inputs differ."""
    for run in all_runs(saved):
        if found := gap(run, saved[2]):
            assert found.extra_vehicles >= 0
            assert found.distance_percent is None or found.distance_percent >= 0


def test_report_is_up_to_date(saved: Saved) -> None:
    assert report.REPORT_PATH.read_text(encoding="utf-8") == render_report(*saved)


def test_report_refuses_different_sets_of_instances(saved: Saved) -> None:
    routewise, reference, best_known = saved
    with pytest.raises(ValueError, match="same instances"):
        render_report(replace(routewise, runs=routewise.runs[1:]), reference, best_known)


def test_summary_figures_match_a_separate_calculation(saved: Saved) -> None:
    text = render_report(*saved)
    for algorithm, label in (
        (Algorithm.NEAREST_FEASIBLE, "Baseline"),
        (Algorithm.CLARKE_WRIGHT_LOCAL_SEARCH, "Full improvement"),
    ):
        runs = [run for run in saved[0].runs if run.algorithm is algorithm]
        complete = [run for run in runs if len({c for r in run.routes for c in r}) == 100]
        customers = sum(len(route) for run in runs for route in run.routes)
        vehicles = sum(len(run.routes) for run in runs)
        best = saved[2].results
        extra = sum(len(run.routes) - best[run.instance].vehicles for run in complete)
        distance = sum(run.objective.distance for run in runs)
        row = next(line for line in text.splitlines() if line.startswith(f"| {label} |"))
        assert [cell.strip() for cell in row.split("|")][2:7] == [
            f"{len(complete)} of 12",
            f"{customers} of 1200",
            f"{vehicles}",
            f"{distance:.2f}",
            f"{extra}",
        ]
