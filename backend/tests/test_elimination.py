import pytest

from app.domain.models import ObjectiveMode, Order
from app.optimization import elimination
from app.optimization.elimination import eliminate_vehicles, reduce_routes
from app.optimization.evaluation import MoveCounts
from tests.helpers import order, problem_with_routes, sequences

BENCHMARK = ObjectiveMode.VEHICLES_THEN_DISTANCE
DISTANCE = ObjectiveMode.OPERATIONAL_DISTANCE

# X is tried first but is too heavy to move. Y fits only between P and Q, because of the windows,
# which turns 8 + 4 units of driving into 18.
FIXTURE: tuple[list[Order], ...] = (
    [order("X", 1, 0, demand=9)],
    [order("Y", 0, 2, demand=2, window=(6, 12))],
    [
        order("P", 0, -3, demand=4, window=(0, 5)),
        order("Q", 0, -4, demand=4, window=(14, 20)),
    ],
)


def test_removes_a_vehicle_after_a_failed_first_candidate_even_if_distance_grows() -> None:
    problem, routes = problem_with_routes(BENCHMARK, *FIXTURE)
    result = eliminate_vehicles(problem, routes)
    assert sequences(result.routes) == {"V1": "X", "V3": "PYQ"}
    assert sum(route.distance for route in routes) == 14
    assert sum(route.distance for route in result.routes) == 20
    # X fails, Y succeeds; then neither X nor the joined route can go.
    assert result.moves == MoveCounts(attempted=4, accepted=1)


def test_operational_goal_rejects_an_elimination_that_costs_more() -> None:
    problem, routes = problem_with_routes(DISTANCE, *FIXTURE)
    result = eliminate_vehicles(problem, routes)
    assert result.routes == routes
    assert result.moves == MoveCounts(attempted=3, accepted=0)


def test_operational_goal_accepts_an_elimination_that_saves() -> None:
    problem, routes = problem_with_routes(DISTANCE, [order("A", 0, 5)], [order("B", 0, 6)])
    [route] = eliminate_vehicles(problem, routes).routes
    assert route.distance == 12


def test_partly_reinserted_route_is_rolled_back() -> None:
    # Neither route can absorb the other. A, the most constrained, fits beside C, but B does not.
    first = [order("A", 0, 1, demand=2, window=(0, 50)), order("B", 0, 2, demand=5)]
    second = [order("C", 0, 3, demand=3), order("D", 0, 4, demand=4), order("E", 0, 5, demand=1)]
    problem, routes = problem_with_routes(BENCHMARK, first, second)
    result = eliminate_vehicles(problem, routes)
    assert result.routes == routes
    assert result.moves == MoveCounts(attempted=2, accepted=0)


def test_stops_at_the_target() -> None:
    problem, routes = problem_with_routes(DISTANCE, *([order(name, 0, 5)] for name in "ABCD"))
    result = reduce_routes(problem, routes, at_any_cost=True, target=3)
    assert len(result.routes) == 3


def test_elimination_the_validator_rejects_is_rolled_back(monkeypatch: pytest.MonkeyPatch) -> None:
    problem, routes = problem_with_routes(BENCHMARK, *FIXTURE)
    monkeypatch.setattr(elimination, "validate_plan", lambda *_: ["violation"])
    assert eliminate_vehicles(problem, routes).routes == routes
