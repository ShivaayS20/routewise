from itertools import combinations

import pytest

from app.domain.models import ObjectiveMode, Route, Scenario
from app.optimization.baseline import nearest_feasible
from app.optimization.evaluation import MoveCounts, Problem
from app.optimization.local_search import two_opt
from app.routing.costs import PlanarCosts
from tests.helpers import random_scenario, sequences, with_order, with_vehicles


def problem_with_route(
    scenario: Scenario, order_ids: str, mode: ObjectiveMode = ObjectiveMode.OPERATIONAL_DISTANCE
) -> tuple[Problem, Route]:
    problem = Problem(scenario, PlanarCosts(scenario), mode)
    orders = {order.id: order for order in scenario.orders}
    route = problem.build(scenario.vehicles[0], [orders[order_id] for order_id in order_ids])
    assert route
    return problem, route


@pytest.fixture
def relaxed(tiny: Scenario) -> Scenario:
    """One vehicle can visit all three orders in any sequence."""
    scenario = with_vehicles(tiny, capacity=12, shift_end=100)
    for order_id in "ABC":
        scenario = with_order(scenario, order_id, window_start=0, window_end=100)
    return scenario


def test_removes_a_crossing(relaxed: Scenario) -> None:
    problem, crossed = problem_with_route(relaxed, "ACB")
    assert crossed.distance == 32
    result = two_opt(problem, [crossed])
    assert result.routes[0].distance == 28
    assert sequences(result.routes) == {"V1": "ABC"}
    assert result.moves == MoveCounts(attempted=6, accepted=1)


def test_keeps_a_crossing_when_windows_forbid_every_shorter_order(relaxed: Scenario) -> None:
    # A-B-C would reach C at 24, and C-B-A would reach A at 26.
    tight = with_order(with_order(relaxed, "C", window_end=20), "A", window_end=10)
    problem, crossed = problem_with_route(tight, "ACB")
    result = two_opt(problem, [crossed])
    assert result.routes == [crossed]
    assert result.moves == MoveCounts(attempted=3, accepted=0)


def test_duration_goal_avoids_waiting(relaxed: Scenario) -> None:
    # A opens late: visiting it last is no shorter, but removes the wait.
    late = with_order(relaxed, "A", window_start=26)
    problem, waiting = problem_with_route(late, "ABC")
    assert two_opt(problem, [waiting]).routes == [waiting]

    problem, waiting = problem_with_route(late, "ABC", ObjectiveMode.OPERATIONAL_DURATION)
    [quicker] = two_opt(problem, [waiting]).routes
    assert sequences([quicker]) == {"V1": "CBA"}
    assert (waiting.depot_return, quicker.depot_return) == (54, 34)
    assert waiting.distance == quicker.distance


@pytest.mark.parametrize("mode", ObjectiveMode)
def test_no_single_reversal_can_improve_the_result(mode: ObjectiveMode) -> None:
    accepted = 0
    for seed in range(60):
        scenario = random_scenario(seed)
        problem = Problem(scenario, PlanarCosts(scenario), mode)
        start = nearest_feasible(problem).routes
        result = two_opt(problem, start)
        assert result.moves
        accepted += result.moves.accepted
        for before, after in zip(start, result.routes, strict=True):
            assert problem.cost(after) <= problem.cost(before)
            assert sorted(sequences([before])[before.vehicle_id]) == sorted(
                sequences([after])[after.vehicle_id]
            )
            orders = problem.orders_on(after)
            for i, j in combinations(range(len(orders) + 1), 2):
                reversed_segment = [*orders[:i], *orders[i:j][::-1], *orders[j:]]
                other = problem.build(problem.vehicle_of(after), reversed_segment)
                assert other is None or problem.cost(other) >= problem.cost(after) - 1e-6
    assert accepted > 0
