from dataclasses import replace
from itertools import product
from math import inf

import pytest

from app.domain.models import ObjectiveMode, Order, Route, Vehicle
from app.domain.plan_validation import validate_plan
from app.optimization.baseline import nearest_feasible
from app.optimization.evaluation import Problem, assemble_plan
from app.optimization.segment_moves import Receiver, or_opt, relocate
from app.routing.costs import PlanarCosts
from tests.helpers import order, problem_with_routes, random_scenario, sequences

BENCHMARK = ObjectiveMode.VEHICLES_THEN_DISTANCE
DISTANCE = ObjectiveMode.OPERATIONAL_DISTANCE
DURATION = ObjectiveMode.OPERATIONAL_DURATION

OPPOSITE = ([order("A", 0, 5), order("B", 0, -5)], [order("C", 0, -6)])


def test_relocate_moves_an_order_to_a_better_route_and_updates_both() -> None:
    problem, routes = problem_with_routes(DISTANCE, *OPPOSITE)
    result = relocate(problem, routes)
    assert sequences(result.routes) == {"V1": "A", "V2": "BC"}
    first, second = result.routes
    assert (first.distance, second.distance) == (10, 12)
    assert [stop.cumulative_load for stop in second.stops] == [1, 2]
    assert [stop.arrival for stop in second.stops] == [5, 6]
    assert (first.depot_return, second.depot_return) == (10, 12)


def test_benchmark_goal_prefers_the_move_that_empties_a_vehicle() -> None:
    problem, routes = problem_with_routes(BENCHMARK, *OPPOSITE)
    assert list(sequences(relocate(problem, routes).routes)) == ["V1"]


def test_relocate_reorders_within_a_route() -> None:
    crossed = [order("A", 6, 0), order("C", 0, 8), order("B", 6, 8)]
    problem, routes = problem_with_routes(DISTANCE, crossed)
    [route] = relocate(problem, routes).routes
    assert (routes[0].distance, route.distance) == (32, 28)


def test_relocate_respects_capacity_and_time_windows() -> None:
    heavy = [order("A", 0, 5, demand=5), order("B", 0, -5, demand=5)]
    problem, routes = problem_with_routes(DISTANCE, heavy, [order("C", 0, -6, demand=6)])
    assert relocate(problem, routes).routes == routes

    # B would reach V2 on time only by making C late.
    late = [order("A", 0, 5), order("B", 0, -5, window=(15, 15))]
    problem, routes = problem_with_routes(DISTANCE, late, [order("C", 0, -20, window=(20, 20))])
    assert sequences(relocate(problem, routes).routes) == {"V1": "AB", "V2": "C"}


def test_or_opt_moves_a_pair_that_single_moves_cannot_improve() -> None:
    # B and D share an address on V2's way. Moving only one saves nothing, because V1 must still
    # go there for the other. A and C are too heavy to share a vehicle.
    first = [order("B", 5, 6), order("D", 5, 6), order("A", 10, 0, demand=8)]
    problem, routes = problem_with_routes(DISTANCE, first, [order("C", 10, 10, demand=8)])
    assert relocate(problem, routes).routes == routes

    result = or_opt(problem, routes)
    assert sequences(result.routes) == {"V1": "A", "V2": "BDC"}
    assert result.moves
    assert result.moves.accepted == 1


def test_only_the_duration_goal_opens_a_vehicle_to_avoid_waiting() -> None:
    early, late = order("A", 0, 1, window=(0, 10)), order("B", 0, 2, window=(60, 70))
    vehicles = (Vehicle("V1", 10, 0, 100), Vehicle("V2", 10, 50, 100))
    problem, routes = problem_with_routes(DURATION, [early, late], vehicles=vehicles)
    result = relocate(problem, routes)
    assert sequences(result.routes) == {"V1": "A", "V2": "B"}
    assert [problem.cost(route) for route in result.routes] == [2, 12]

    problem, routes = problem_with_routes(DISTANCE, [early, late], vehicles=vehicles)
    assert relocate(problem, routes).routes == routes


@pytest.mark.parametrize("mode", ObjectiveMode)
@pytest.mark.parametrize("lengths", [(1,), (2, 3)])
def test_no_move_improves_the_result_when_every_route_is_rebuilt(
    mode: ObjectiveMode, lengths: tuple[int, ...]
) -> None:
    """Check against a simple search with none of the shortcuts, in roomy random scenarios."""
    accepted = 0
    for seed in range(40):
        problem, start = roomy_problem(seed, mode)
        result = relocate(problem, start) if lengths == (1,) else or_opt(problem, start)
        assert result.moves
        accepted += result.moves.accepted
        plan = assemble_plan(problem.scenario, "test", mode, result.routes, problem.costs)
        assert validate_plan(problem.scenario, plan, problem.costs) == []
        assert served(result.routes) == served(start)
        assert not improving_move_exists(problem, result.routes, lengths)
    assert accepted > 0


def test_early_refusal_agrees_with_rebuilding_the_route() -> None:
    accepted = refused = 0
    for seed in range(60):
        problem, routes = roomy_problem(seed, DISTANCE)
        for route in routes:
            on_route = problem.orders_on(route)
            vehicle = problem.vehicle_of(route)
            receiver = Receiver(problem, vehicle, route)
            for other in problem.scenario.orders:
                for position in range(len(on_route) + 1):
                    if other in on_route:
                        continue
                    rebuilt = problem.build(
                        vehicle, [*on_route[:position], other, *on_route[position:]]
                    )
                    assert receiver.insert([other], position, inf) == rebuilt
                    if rebuilt:
                        assert receiver.insert([other], position, rebuilt.distance) == rebuilt
                        assert receiver.insert([other], position, rebuilt.distance - 1) is None
                    accepted += rebuilt is not None
                    refused += rebuilt is None
    assert min(accepted, refused) > 100


def roomy_problem(seed: int, mode: ObjectiveMode) -> tuple[Problem, list[Route]]:
    """Long shifts, large vehicles and wide windows give routes long enough to rearrange."""
    scenario = random_scenario(seed)
    scenario = replace(
        scenario,
        vehicles=tuple(
            replace(v, capacity=v.capacity * 2, shift_end=600) for v in scenario.vehicles
        ),
        orders=tuple(replace(o, window_end=o.window_end + 200) for o in scenario.orders),
    )
    problem = Problem(scenario, PlanarCosts(scenario), mode)
    return problem, nearest_feasible(problem).routes


def served(routes: list[Route]) -> list[str]:
    return sorted(stop.order_id for route in routes for stop in route.stops)


def improving_move_exists(problem: Problem, routes: list[Route], lengths: tuple[int, ...]) -> bool:
    current = {route.vehicle_id: problem.orders_on(route) for route in routes}
    before = plan_key(problem, current)
    assert before
    for source, target in product(current, problem.scenario.vehicles):
        for length in lengths:
            for start in range(len(current[source]) - length + 1):
                segment = current[source][start : start + length]
                changed = {**current, source: [o for o in current[source] if o not in segment]}
                receiving = changed.get(target.id, [])
                for position in range(len(receiving) + 1):
                    extended = [*receiving[:position], *segment, *receiving[position:]]
                    after = plan_key(problem, {**changed, target.id: extended})
                    if after and after < (before[0], before[1] - 1e-5):
                        return True
    return False


def plan_key(problem: Problem, sequences: dict[str, list[Order]]) -> tuple[int, float] | None:
    vehicles = {vehicle.id: vehicle for vehicle in problem.scenario.vehicles}
    routes = [problem.build(vehicles[key], orders) for key, orders in sequences.items() if orders]
    built = [route for route in routes if route]
    if len(built) < len(routes):
        return None
    vehicle_count = len(built) if problem.mode is BENCHMARK else 0
    return vehicle_count, sum(problem.cost(route) for route in built)
