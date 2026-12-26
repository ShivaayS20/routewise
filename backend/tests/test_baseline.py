from dataclasses import replace

from app.domain.models import Location, ObjectiveMode, Route, Scenario
from app.optimization.baseline import nearest_feasible
from app.optimization.evaluation import Problem
from app.routing.costs import PlanarCosts, TravelCosts
from tests.helpers import BlockedCosts, sequences, with_order, with_vehicles


def solve(scenario: Scenario, costs: TravelCosts | None = None) -> list[Route]:
    mode = ObjectiveMode.OPERATIONAL_DISTANCE
    return nearest_feasible(Problem(scenario, costs or PlanarCosts(scenario), mode)).routes


def test_tiny_scenario_routes(tiny: Scenario) -> None:
    assert sequences(solve(tiny)) == {"V1": "AB", "V2": "C"}
    assert sum(route.distance for route in solve(tiny)) == 40


def test_skips_the_nearest_order_when_it_does_not_fit(tiny: Scenario) -> None:
    assert sequences(solve(with_order(tiny, "A", demand=9))) == {"V1": "C", "V2": "B"}


def test_equal_distances_are_settled_by_order_id(tiny: Scenario) -> None:
    tied = with_order(tiny, "C", location=Location(-6, 0), window_start=0)
    one_stop_each = with_vehicles(tied, capacity=4)
    for scenario in (
        one_stop_each,
        replace(one_stop_each, orders=tuple(reversed(one_stop_each.orders))),
    ):
        assert sequences(solve(scenario)) == {"V1": "A", "V2": "C"}


def test_vehicle_that_can_serve_nothing_gets_no_route(tiny: Scenario) -> None:
    small, large = tiny.vehicles
    scenario = replace(tiny, vehicles=(replace(small, capacity=1), large))
    assert sequences(solve(scenario)) == {"V2": "AB"}


def test_blocked_leg_is_avoided(tiny: Scenario) -> None:
    assert sequences(solve(tiny, BlockedCosts(tiny, ("A", "B")))) == {"V1": "AC", "V2": "B"}
