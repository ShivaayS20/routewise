from dataclasses import replace
from itertools import product
from pathlib import Path

import pytest
from pydantic import TypeAdapter

from app.benchmarks import comparison, or_tools
from app.benchmarks.comparison import OrToolsReport, render_comparison
from app.benchmarks.or_tools import (
    SCALE,
    build_integer_model,
    scale_down,
    scale_nearest,
    scale_up,
    solve_with_or_tools,
    vehicle_cost,
)
from app.benchmarks.runner import INSTANCE_DIR, RESULTS_PATH, BenchmarkReport
from app.benchmarks.solomon import load_solomon
from app.domain.models import Location, PlanStatus, Scenario
from app.optimization.evaluation import Problem
from app.routing.costs import PlanarCosts
from tests.helpers import BlockedCosts, with_order, with_vehicles


def test_whole_scaled_values_are_not_moved_by_rounding() -> None:
    for units in range(20_000):
        value = units / SCALE
        assert scale_up(value) == scale_down(value) == scale_nearest(value) == units


def test_values_between_steps_round_in_the_documented_direction() -> None:
    assert (scale_up(1.00001), scale_down(1.00009)) == (10_001, 10_000)
    assert (scale_nearest(1.00004), scale_nearest(1.00006)) == (10_000, 10_001)


def test_model_rounds_only_towards_stricter_limits(tiny: Scenario) -> None:
    scenario = with_order(
        tiny,
        "A",
        location=Location(1, 1),
        demand=1.00001,
        window_start=2.00001,
        window_end=9.00009,
        service_duration=0.00001,
    )
    scenario = with_vehicles(scenario, capacity=8.00009, shift_end=60.00009)
    model = build_integer_model(scenario, PlanarCosts(scenario))
    assert model.demands[:2] == [0, 10_001]
    assert model.capacities == [80_000, 80_000]
    assert model.windows[0] == (20_001, 90_000)
    assert model.shifts == [(0, 600_000)] * 2
    # The square root of 2 is 1.41421356: distance goes to nearest and time goes up. Travel to A
    # has no service time, and leaving A adds its own, rounded separately.
    assert (model.distances[0][1], model.times[0][1], model.times[1][0]) == (14_142, 14_143, 14_144)


def test_vehicle_cost_outweighs_every_possible_distance() -> None:
    distances = [[0, 7, 3], [7, 0, 9], [3, 9, 0]]
    cost = vehicle_cost(distances, vehicle_count=4)
    assert cost == (2 + 4) * 9 + 1
    # The most a plan can drive is one leg per order plus one per used vehicle.
    longest_plan, shortest_plan = (2 + 4) * 9, 0
    assert 1 * cost + longest_plan < 2 * cost + shortest_plan


def test_values_too_large_for_the_solver_are_refused(tiny: Scenario) -> None:
    distant = with_order(tiny, "A", location=Location(1e14, 0))
    with pytest.raises(OverflowError):
        build_integer_model(distant, PlanarCosts(distant))


def test_missing_path_is_refused(tiny: Scenario) -> None:
    with pytest.raises(ValueError, match="no path from A to B"):
        build_integer_model(tiny, BlockedCosts(tiny, ("A", "B")))


def test_solves_the_tiny_scenario_with_full_precision_results(tiny: Scenario) -> None:
    run = solve_with_or_tools(tiny, PlanarCosts(tiny), time_limit_seconds=1)
    assert run.plan.status is PlanStatus.FEASIBLE
    assert (run.objective.vehicles_used, run.objective.distance) == (2, 36)


def test_a_vehicle_is_saved_even_when_that_adds_distance(tiny: Scenario) -> None:
    # Served alone, B adds 2 to A's 20. Fitting it between A and C, as its window demands, forces
    # the vehicle to drive back and forth.
    scenario = with_vehicles(tiny, capacity=20, shift_end=200)
    scenario = with_order(
        scenario, "A", location=Location(0, 10), window_start=0, window_end=10, service_duration=0
    )
    scenario = with_order(
        scenario, "B", location=Location(0, 1), window_start=19, window_end=20, service_duration=0
    )
    scenario = with_order(
        scenario, "C", location=Location(0, 10), window_start=40, window_end=50, service_duration=0
    )
    run = solve_with_or_tools(scenario, PlanarCosts(scenario), time_limit_seconds=1)
    assert (run.objective.vehicles_used, run.objective.distance) == (1, 38)


@pytest.mark.parametrize(("closes", "served"), [(9.9999, 0), (10, 3), (10.0001, 3)])
def test_time_window_limit_is_exact_to_one_scaled_step(
    tiny: Scenario, closes: float, served: int
) -> None:
    # B is 10 away, so it can be reached at exactly 10 and no earlier.
    scenario = with_order(tiny, "B", window_start=0, window_end=closes)
    scenario = with_order(scenario, "C", window_start=0, window_end=60)
    scenario = replace(scenario, vehicles=tuple(replace(tiny.vehicles[0], id=i) for i in "XYZ"))
    run = solve_with_or_tools(scenario, PlanarCosts(scenario), time_limit_seconds=1)
    assert run.objective.served_orders == served
    expected = PlanStatus.FEASIBLE if served else PlanStatus.NO_FEASIBLE_SOLUTION
    assert run.plan.status is expected


def test_infeasible_solver_output_is_never_reported(
    tiny: Scenario, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(or_tools, "_search", lambda *_: ("ROUTING_SUCCESS", [[1, 2, 3], []]))
    with pytest.raises(RuntimeError, match="infeasible at full precision"):
        solve_with_or_tools(tiny, PlanarCosts(tiny), time_limit_seconds=1)


@pytest.fixture
def saved() -> tuple[BenchmarkReport, OrToolsReport]:
    return (
        TypeAdapter(BenchmarkReport).validate_json(RESULTS_PATH.read_bytes()),
        TypeAdapter(OrToolsReport).validate_json(comparison.OR_TOOLS_PATH.read_bytes()),
    )


def test_saved_or_tools_results_can_be_rebuilt(
    saved: tuple[BenchmarkReport, OrToolsReport],
) -> None:
    _, reference = saved
    paths: dict[str, Path] = {p.stem: p for p in INSTANCE_DIR.glob("*.txt")}
    expected = set(product(paths, comparison.TIME_LIMITS_SECONDS))
    assert {(run.instance, run.time_limit_seconds) for run in reference.runs} == expected
    for run in reference.runs:
        scenario = load_solomon(paths[run.instance])
        costs = PlanarCosts(scenario)
        problem = Problem(scenario, costs, reference.objective_mode)
        orders = {order.id: order for order in scenario.orders}
        routes = [
            problem.build(scenario.vehicles[0], [orders[order_id] for order_id in route])
            for route in run.routes
        ]
        assert all(routes)
        distance = sum(route.distance for route in routes if route)
        assert distance == pytest.approx(run.objective.distance)
        assert run.vehicle_cost == build_integer_model(scenario, costs).vehicle_cost


def test_report_matches_the_saved_results(saved: tuple[BenchmarkReport, OrToolsReport]) -> None:
    assert comparison.REPORT_PATH.read_text(encoding="utf-8") == render_comparison(*saved)


def test_report_shows_failures_and_refuses_mismatched_files(
    saved: tuple[BenchmarkReport, OrToolsReport],
) -> None:
    routewise, reference = saved
    first, *others = reference.runs
    failed = replace(first, status=PlanStatus.NO_FEASIBLE_SOLUTION)
    report = render_comparison(routewise, replace(reference, runs=(failed, *others)))
    assert report.count("no full plan") == 1

    other_file = replace(first, instance_sha256="0")
    with pytest.raises(ValueError, match="different instance files"):
        render_comparison(routewise, replace(reference, runs=(other_file, *others)))
