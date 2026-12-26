from dataclasses import replace

from app.domain.models import ObjectiveMode, Plan
from app.domain.objective import Objective, measure, route_cost

BENCHMARK = ObjectiveMode.VEHICLES_THEN_DISTANCE
OPERATIONAL = ObjectiveMode.OPERATIONAL_DISTANCE

BASE = Objective(served_orders=10, unserved_orders=0, vehicles_used=3, distance=100, duration=200)


def test_measure_hand_checked_plan(best_tiny_plan: Plan) -> None:
    assert measure(best_tiny_plan) == Objective(
        served_orders=3, unserved_orders=0, vehicles_used=2, distance=36, duration=44
    )


def test_benchmark_prefers_fewer_vehicles_despite_longer_distance() -> None:
    fewer_vehicles = replace(BASE, vehicles_used=2, distance=9999)
    assert fewer_vehicles.key(BENCHMARK) < BASE.key(BENCHMARK)
    assert fewer_vehicles.key(OPERATIONAL) > BASE.key(OPERATIONAL)


def test_benchmark_prefers_shorter_distance_at_equal_vehicles() -> None:
    assert replace(BASE, distance=99).key(BENCHMARK) < BASE.key(BENCHMARK)


def test_serving_more_orders_beats_distance_in_both_modes() -> None:
    dropped_order = replace(BASE, served_orders=9, unserved_orders=1, vehicles_used=1, distance=1)
    for mode in ObjectiveMode:
        assert BASE.key(mode) < dropped_order.key(mode)


def test_operational_goal_decides_between_distance_and_duration() -> None:
    shorter = replace(BASE, distance=90, duration=210)
    assert shorter.key(OPERATIONAL) < BASE.key(OPERATIONAL)
    assert shorter.key(ObjectiveMode.OPERATIONAL_DURATION) > BASE.key(
        ObjectiveMode.OPERATIONAL_DURATION
    )


def test_route_cost_follows_the_goal(best_tiny_plan: Plan) -> None:
    route = best_tiny_plan.routes[0]
    assert route_cost(route, BENCHMARK) == route_cost(route, OPERATIONAL) == 24
    assert route_cost(route, ObjectiveMode.OPERATIONAL_DURATION) == 30
