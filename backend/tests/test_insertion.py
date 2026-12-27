from dataclasses import replace

from app.domain.models import Location, ObjectiveMode, Plan, Route, Scenario
from app.optimization.evaluation import Problem
from app.optimization.insertion import best_insertion, most_constrained_first
from app.routing.costs import PlanarCosts
from tests.helpers import sequences, with_order, with_vehicles


def insert_a(scenario: Scenario, plan: Plan, mode: ObjectiveMode) -> Route | None:
    problem = Problem(scenario, PlanarCosts(scenario), mode)
    return best_insertion(problem, {"V1": plan.routes[0]}, scenario.orders[0])


def test_uses_the_cheapest_position(tiny: Scenario, best_tiny_plan: Plan) -> None:
    roomy = with_vehicles(tiny, capacity=12)
    route = insert_a(roomy, best_tiny_plan, ObjectiveMode.OPERATIONAL_DISTANCE)
    assert route
    assert sequences([route]) == {"V1": "ABC"}
    assert route.distance == 28


def test_opens_a_vehicle_only_when_the_others_are_full(
    tiny: Scenario, best_tiny_plan: Plan
) -> None:
    for mode in ObjectiveMode:
        route = insert_a(tiny, best_tiny_plan, mode)
        assert route
        assert sequences([route]) == {"V2": "A"}


def test_only_the_benchmark_goal_avoids_opening_a_vehicle_at_equal_cost(
    tiny: Scenario, best_tiny_plan: Plan
) -> None:
    # A lies directly behind the depot from C and opens late, so visiting it last or with the
    # unused V2 both add 2. V2 is listed first, so it wins the tie unless opening it counts.
    late = with_vehicles(tiny, capacity=12, shift_end=100)
    late = with_order(late, "A", location=Location(0, -1), window_start=40, window_end=60)
    late = replace(late, vehicles=late.vehicles[::-1])
    benchmark = insert_a(late, best_tiny_plan, ObjectiveMode.VEHICLES_THEN_DISTANCE)
    operational = insert_a(late, best_tiny_plan, ObjectiveMode.OPERATIONAL_DISTANCE)
    assert benchmark and operational
    assert sequences([benchmark]) == {"V1": "BCA"}
    assert sequences([operational]) == {"V2": "A"}


def test_returns_nothing_when_no_vehicle_has_room(tiny: Scenario, best_tiny_plan: Plan) -> None:
    oversized = with_order(tiny, "A", demand=9)
    assert insert_a(oversized, best_tiny_plan, ObjectiveMode.OPERATIONAL_DISTANCE) is None


def test_can_be_told_not_to_open_a_vehicle(tiny: Scenario, best_tiny_plan: Plan) -> None:
    problem = Problem(tiny, PlanarCosts(tiny), ObjectiveMode.OPERATIONAL_DISTANCE)
    routes = {"V1": best_tiny_plan.routes[0]}
    assert best_insertion(problem, routes, tiny.orders[0], may_open_vehicle=False) is None


def test_most_constrained_order_comes_first(tiny: Scenario) -> None:
    ordered = sorted(tiny.orders, key=most_constrained_first)
    assert [order.id for order in ordered] == ["C", "B", "A"]
