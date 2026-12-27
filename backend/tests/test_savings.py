from dataclasses import replace

import pytest

from app.domain.models import Location, ObjectiveMode, Scenario
from app.optimization.evaluation import MoveCounts, Problem, StepResult
from app.optimization.savings import clarke_wright
from app.routing.costs import PlanarCosts, TravelCosts
from app.routing.road_network import Road, RoadCosts, RoadNetwork
from tests.helpers import (
    BlockedCosts,
    order,
    problem_with_routes,
    sequences,
    with_order,
    with_vehicles,
)

DISTANCE = ObjectiveMode.OPERATIONAL_DISTANCE
BENCHMARK = ObjectiveMode.VEHICLES_THEN_DISTANCE


def solve(
    scenario: Scenario, costs: TravelCosts | None = None, mode: ObjectiveMode = DISTANCE
) -> StepResult:
    return clarke_wright(Problem(scenario, costs or PlanarCosts(scenario), mode))


def test_finds_the_best_tiny_plan(tiny: Scenario) -> None:
    result = solve(tiny)
    assert sequences(result.routes) == {"V1": "BC", "V2": "A"}
    assert sum(route.distance for route in result.routes) == 36
    # B to C saves 12 and is accepted. A to B and C to A then exceed capacity. The other joins no
    # longer connect the end of one route to the start of another.
    assert result.moves == MoveCounts(attempted=3, accepted=1)


def test_join_that_misses_a_window_is_rejected(tiny: Scenario) -> None:
    # C now closes at 17, but B to C arrives at 18. A is then the better partner for B.
    result = solve(with_order(tiny, "C", window_start=0, window_end=17))
    assert sequences(result.routes) == {"V1": "CB", "V2": "A"}


def test_join_that_overruns_the_shift_is_rejected(tiny: Scenario) -> None:
    result = solve(with_vehicles(tiny, shift_end=29))
    assert "BC" not in sequences(result.routes).values()


def test_smaller_fleet_keeps_the_fullest_route(tiny: Scenario) -> None:
    result = solve(replace(tiny, vehicles=tiny.vehicles[:1]))
    assert sequences(result.routes) == {"V1": "BC"}


def test_order_left_without_a_vehicle_is_inserted_where_it_fits(tiny: Scenario) -> None:
    # B to C is joined first. A must then go between them, which joining route ends cannot do.
    scenario = with_vehicles(replace(tiny, vehicles=tiny.vehicles[:1]), capacity=12)
    scenario = with_order(scenario, "A", location=Location(3, 4), window_start=15, window_end=18)
    assert sequences(solve(scenario).routes) == {"V1": "BAC"}


def test_routes_are_joined_without_a_saving_when_vehicles_run_out(tiny: Scenario) -> None:
    # A and C lie in opposite directions, so joining them saves nothing.
    opposite = with_order(tiny, "C", location=Location(-6, 0), window_start=0, window_end=60)
    opposite = replace(opposite, vehicles=tiny.vehicles[:1])
    opposite = replace(opposite, orders=(opposite.orders[0], opposite.orders[2]))
    [route] = solve(opposite).routes
    assert {stop.order_id for stop in route.stops} == {"A", "C"}


@pytest.mark.parametrize(("mode", "vehicle_count"), [(DISTANCE, 2), (BENCHMARK, 1)])
def test_only_the_benchmark_goal_joins_routes_at_a_loss(
    tiny: Scenario, mode: ObjectiveMode, vehicle_count: int
) -> None:
    detour = [
        Road("depot", "A", 1, 1),
        Road("A", "depot", 1, 1),
        Road("depot", "C", 1, 1),
        Road("C", "depot", 1, 1),
        Road("A", "C", 9, 1),
    ]
    scenario = replace(tiny, orders=(tiny.orders[0], tiny.orders[2]))
    costs = RoadCosts(RoadNetwork(detour), {"depot": "depot", "A": "A", "C": "C"})
    assert len(solve(scenario, costs, mode).routes) == vehicle_count


def test_large_routes_get_large_vehicles_whatever_their_order(tiny: Scenario) -> None:
    small, large = replace(tiny.vehicles[0], capacity=4), tiny.vehicles[1]
    for vehicles in ((small, large), (large, small)):
        routes = solve(replace(tiny, vehicles=vehicles)).routes
        assert sequences(routes) == {"V1": "A", "V2": "BC"}


def test_missing_path_is_never_joined(tiny: Scenario) -> None:
    routes = solve(tiny, BlockedCosts(tiny, ("B", "C"))).routes
    assert "BC" not in sequences(routes).values()


def test_unservable_order_is_left_out(tiny: Scenario) -> None:
    assert sequences(solve(with_order(tiny, "A", demand=9)).routes) == {"V1": "BC"}


def test_input_order_does_not_matter(tiny: Scenario) -> None:
    shuffled = replace(tiny, orders=tuple(reversed(tiny.orders)))
    assert solve(shuffled) == solve(tiny)


def test_surplus_route_is_eliminated_when_that_serves_more_orders() -> None:
    # Joining ends leaves A-C, P-Q and D for two vehicles. D fits nowhere else, and as the shortest
    # route it would go unserved, but P-Q can move between A and C.
    first = [order("A", 0, 20, demand=2, window=(0, 20)), order("C", 0, 20, 2, (40, 100))]
    second = [order("P", 0, 10, demand=2, window=(30, 30)), order("Q", 0, 11, 2, (31, 31))]
    third = [order("D", 0, -10, demand=9)]
    problem, _ = problem_with_routes(DISTANCE, first, second, third)
    fleet = problem.scenario.vehicles[:2]
    problem = Problem(replace(problem.scenario, vehicles=fleet), problem.costs, DISTANCE)
    assert sorted(sequences(clarke_wright(problem).routes).values()) == ["APQC", "D"]
