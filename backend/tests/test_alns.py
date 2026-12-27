from dataclasses import replace
from random import Random

import pytest

from app.domain.models import ObjectiveMode, Route, Scenario
from app.domain.objective import measure
from app.domain.plan_validation import validate_plan
from app.optimization.alns import (
    DESTROY,
    LOWEST_WEIGHT,
    REPAIR,
    Network,
    Search,
    SearchSettings,
    Solution,
    Tour,
    adaptive_search,
)
from app.optimization.evaluation import Problem, assemble_plan
from app.optimization.savings import clarke_wright
from app.routing.costs import PlanarCosts
from tests.helpers import BlockedCosts, random_scenario

SHORT = SearchSettings(rounds=150, fleet_rounds=80, segment=20)


def problem_for(seed: int, mode: ObjectiveMode) -> Problem:
    scenario = random_scenario(seed)
    return Problem(scenario, PlanarCosts(scenario), mode)


def random_tours(problem: Problem, rng: Random) -> list[Route]:
    """Return feasible routes with the orders in no sensible sequence."""
    routes = []
    orders = list(problem.scenario.orders)
    rng.shuffle(orders)
    for vehicle in problem.scenario.vehicles:
        chosen: list[object] = []
        route = None
        for order in list(orders):
            longer = problem.build(vehicle, [*chosen, order])  # type: ignore[list-item]
            if longer:
                route = longer
                chosen.append(order)
                orders.remove(order)
        if route:
            routes.append(route)
    return routes


@pytest.mark.parametrize("mode", ObjectiveMode)
def test_insertion_prices_match_rebuilding_the_route(mode: ObjectiveMode) -> None:
    """The quick price must find the same best position as trying every one in full."""
    compared = infeasible = 0
    for seed in range(60):
        problem = problem_for(seed, mode)
        network = Network(problem)
        for route in random_tours(problem, Random(seed)):
            vehicle = problem.vehicle_of(route)
            index = problem.scenario.vehicles.index(vehicle)
            on_route = problem.orders_on(route)
            stops = [0, *(network.number[order.id] for order in on_route), 0]
            tour = Tour(network, index, stops)
            assert tour.cost == pytest.approx(problem.cost(route))
            assert tour.on_time
            for order in problem.scenario.orders:
                if order in on_route:
                    continue
                costs = [
                    problem.cost(built) - problem.cost(route)
                    for position in range(len(on_route) + 1)
                    if (
                        built := problem.build(
                            vehicle, [*on_route[:position], order, *on_route[position:]]
                        )
                    )
                ]
                found = network.best_place(tour, network.number[order.id])
                if costs:
                    assert found
                    assert found[0] == pytest.approx(min(costs))
                    compared += 1
                else:
                    assert found is None
                    infeasible += 1
    assert compared > 100
    assert infeasible > 100


@pytest.mark.parametrize("mode", ObjectiveMode)
def test_search_is_valid_repeatable_and_never_worse(mode: ObjectiveMode) -> None:
    improved = 0
    for seed in range(40):
        problem = problem_for(seed, mode)
        start = random_tours(problem, Random(seed))
        result = adaptive_search(problem, start, SHORT)
        assert adaptive_search(problem, start, SHORT) == result
        plans = [
            assemble_plan(problem.scenario, "test", mode, routes, problem.costs)
            for routes in (start, result.routes)
        ]
        assert validate_plan(problem.scenario, plans[1], problem.costs) == []
        before, after = (measure(plan).key(mode) for plan in plans)
        assert after[:-1] <= before[:-1]
        if after[:-1] == before[:-1]:
            assert after[-1] <= before[-1] + 1e-6
        improved += after < before
    assert improved > 10


def test_seed_and_rounds_control_the_search() -> None:
    problem = problem_for(3, ObjectiveMode.OPERATIONAL_DISTANCE)
    start = clarke_wright(problem).routes
    result = adaptive_search(problem, start, SHORT)
    other = adaptive_search(problem, start, replace(SHORT, seed=2))
    assert result.moves
    assert result.moves.attempted == SHORT.rounds
    assert result.operators != other.operators
    none = adaptive_search(problem, start, replace(SHORT, rounds=0))
    assert none.routes == start


@pytest.mark.parametrize("name", DESTROY)
def test_removal_takes_the_asked_number_of_served_orders(name: str) -> None:
    problem = problem_for(5, ObjectiveMode.OPERATIONAL_DISTANCE)
    search = Search(problem, SHORT)
    network = search.network
    everyone = [0, *network.number.values(), 0]
    solution = Solution({0: Tour(network, 0, everyone)}, [])
    removed = DESTROY[name](search, solution, 3)
    assert len(set(removed)) == len(removed) == 3
    assert set(removed) <= set(network.number.values())
    assert DESTROY[name](search, Solution({}, []), 3) == []
    assert len(DESTROY[name](search, solution, 999)) == len(network.number)


def test_weights_move_towards_rewards_and_stay_positive() -> None:
    search = Search(
        problem_for(1, ObjectiveMode.OPERATIONAL_DISTANCE), replace(SHORT, reaction=0.5)
    )
    scores = {name: [0.0, 4] for name in (*DESTROY, *REPAIR)}
    scores["random_removal"] = [12.0, 4]
    scores["worst_removal"] = [0.0, 0]
    search._adapt(scores)
    assert search.weights["random_removal"] == 2
    assert search.weights["worst_removal"] == 1
    assert search.weights["related_removal"] == 0.5
    for _ in range(20):
        search._adapt({"related_removal": [0.0, 1]})
    assert search.weights["related_removal"] == LOWEST_WEIGHT


def test_missing_paths_are_never_used(tiny: Scenario) -> None:
    costs = BlockedCosts(tiny, ("depot", "A"), ("B", "C"))
    problem = Problem(tiny, costs, ObjectiveMode.OPERATIONAL_DISTANCE)
    result = adaptive_search(problem, clarke_wright(problem).routes, SHORT)
    plan = assemble_plan(tiny, "test", problem.mode, result.routes, costs)
    assert validate_plan(tiny, plan, costs) == []
