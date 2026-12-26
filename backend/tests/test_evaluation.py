from dataclasses import replace

import pytest

from app.domain.models import (
    ObjectiveMode,
    Plan,
    PlanStatus,
    Route,
    Scenario,
    UnservedOrder,
    UnservedReason,
)
from app.optimization.evaluation import assemble_plan, build_route
from app.routing.costs import PlanarCosts
from tests.helpers import BlockedCosts, with_order, with_vehicles


def build(scenario: Scenario, order_ids: str) -> Route | UnservedReason:
    orders = {order.id: order for order in scenario.orders}
    sequence = [orders[order_id] for order_id in order_ids]
    return build_route(scenario.depot.id, scenario.vehicles[0], sequence, PlanarCosts(scenario))


def test_schedule_matches_the_hand_checked_route(tiny: Scenario, best_tiny_plan: Plan) -> None:
    assert build(tiny, "BC") == best_tiny_plan.routes[0]


def test_first_broken_constraint_is_named(tiny: Scenario) -> None:
    assert build(tiny, "ABC") is UnservedReason.CAPACITY
    assert build(tiny, "CB") is UnservedReason.TIME_WINDOW
    assert build(with_vehicles(tiny, shift_end=29), "BC") is UnservedReason.SHIFT


@pytest.mark.parametrize("blocked", [("depot", "A"), ("A", "depot")])
def test_missing_path_makes_an_order_unreachable(tiny: Scenario, blocked: tuple[str, str]) -> None:
    costs = BlockedCosts(tiny, blocked)
    result = build_route("depot", tiny.vehicles[0], tiny.orders[:1], costs)
    assert result is UnservedReason.UNREACHABLE


@pytest.mark.parametrize(
    ("changes", "reason"),
    [
        ({"demand": 9}, UnservedReason.CAPACITY),
        ({"window_end": 5}, UnservedReason.TIME_WINDOW),
        ({"service_duration": 60}, UnservedReason.SHIFT),
        ({}, UnservedReason.NO_FEASIBLE_INSERTION),
    ],
)
def test_unserved_reason(
    tiny: Scenario, best_tiny_plan: Plan, changes: dict[str, float], reason: UnservedReason
) -> None:
    scenario = with_order(tiny, "A", **changes)
    plan = assemble_plan(
        scenario,
        "test",
        ObjectiveMode.OPERATIONAL_DISTANCE,
        best_tiny_plan.routes[:1],
        PlanarCosts(scenario),
    )
    assert plan.unserved == (UnservedOrder("A", reason),)


def test_time_limit_outranks_a_smaller_vehicles_capacity(tiny: Scenario) -> None:
    scenario = with_order(tiny, "A", window_end=5)
    small = replace(tiny.vehicles[1], capacity=1)
    for vehicles in ((small, tiny.vehicles[0]), (tiny.vehicles[0], small)):
        mixed = replace(scenario, vehicles=vehicles)
        plan = assemble_plan(
            mixed, "test", ObjectiveMode.OPERATIONAL_DISTANCE, [], PlanarCosts(mixed)
        )
        assert plan.unserved[0] == UnservedOrder("A", UnservedReason.TIME_WINDOW)


@pytest.mark.parametrize(
    ("mode", "route_count", "status"),
    [
        (ObjectiveMode.OPERATIONAL_DISTANCE, 1, PlanStatus.FEASIBLE),
        (ObjectiveMode.OPERATIONAL_DISTANCE, 0, PlanStatus.NO_FEASIBLE_SOLUTION),
        (ObjectiveMode.VEHICLES_THEN_DISTANCE, 2, PlanStatus.FEASIBLE),
        (ObjectiveMode.VEHICLES_THEN_DISTANCE, 1, PlanStatus.NO_FEASIBLE_SOLUTION),
    ],
)
def test_plan_status(
    tiny: Scenario,
    best_tiny_plan: Plan,
    mode: ObjectiveMode,
    route_count: int,
    status: PlanStatus,
) -> None:
    routes = best_tiny_plan.routes[:route_count]
    assert assemble_plan(tiny, "test", mode, routes, PlanarCosts(tiny)).status is status
