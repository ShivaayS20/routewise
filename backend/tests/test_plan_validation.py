from dataclasses import replace
from math import nan
from typing import Any

import pytest

from app.domain.models import (
    ObjectiveMode,
    Plan,
    PlanStatus,
    Route,
    Scenario,
    Stop,
    UnservedOrder,
    UnservedReason,
)
from app.domain.plan_validation import Violation, ViolationCode, validate_plan
from app.optimization.evaluation import build_route
from app.routing.costs import PlanarCosts
from tests.helpers import BlockedCosts, with_order, with_vehicles

A_UNSERVED = UnservedOrder("A", UnservedReason.NO_FEASIBLE_INSERTION)


def check(scenario: Scenario, plan: Plan) -> list[Violation]:
    return validate_plan(scenario, plan, PlanarCosts(scenario))


def codes(scenario: Scenario, plan: Plan) -> list[ViolationCode]:
    return [violation.code for violation in check(scenario, plan)]


def with_first_route(plan: Plan, **changes: Any) -> Plan:
    return replace(plan, routes=(replace(plan.routes[0], **changes), *plan.routes[1:]))


def test_hand_checked_plan_is_valid(tiny: Scenario, best_tiny_plan: Plan) -> None:
    assert check(tiny, best_tiny_plan) == []


def test_unserved_order_is_valid_when_listed(tiny: Scenario, best_tiny_plan: Plan) -> None:
    plan = replace(best_tiny_plan, routes=best_tiny_plan.routes[:1], unserved=(A_UNSERVED,))
    assert check(tiny, plan) == []


def test_later_depot_departure_is_valid(tiny: Scenario, best_tiny_plan: Plan) -> None:
    late_start = Route("V2", 5, (Stop("A", 11, 11, 13, 4),), 19, 12)
    assert check(tiny, replace(best_tiny_plan, routes=(best_tiny_plan.routes[0], late_start))) == []


def test_reversed_route_misses_a_window(tiny: Scenario, best_tiny_plan: Plan) -> None:
    stops = (Stop("C", 8, 20, 22, 4), Stop("B", 28, 28, 30, 8))
    plan = with_first_route(best_tiny_plan, stops=stops, depot_return=40)
    [violation] = check(tiny, plan)
    assert violation == Violation(
        ViolationCode.TIME_WINDOW,
        "vehicle V1: order B starts at 28, after its window closes at 20",
        vehicle_id="V1",
        order_id="B",
    )


# B is reached at 10 and V1 returns at 30; the tolerance is 1e-6.
@pytest.mark.parametrize(
    ("offset", "accepted"), [(1, True), (0, True), (-5e-7, True), (-2e-6, False), (-1, False)]
)
def test_time_limits_at_the_boundary(
    tiny: Scenario, best_tiny_plan: Plan, offset: float, accepted: bool
) -> None:
    window = with_order(tiny, "B", window_end=10 + offset)
    shift = with_vehicles(tiny, shift_end=30 + offset)
    assert codes(window, best_tiny_plan) == ([] if accepted else [ViolationCode.TIME_WINDOW])
    assert codes(shift, best_tiny_plan) == ([] if accepted else [ViolationCode.SHIFT])


# B is reached at 10, so service waits only when the window opens later than that.
@pytest.mark.parametrize(("opens", "starts"), [(9.5, 10), (10, 10), (10.5, 10.5)])
def test_waiting_at_the_window_opening(tiny: Scenario, opens: float, starts: float) -> None:
    scenario = with_order(tiny, "B", window_start=opens)
    stop = Stop("B", 10, starts, starts + 2, 4)
    others = tuple(
        UnservedOrder(order_id, UnservedReason.NO_FEASIBLE_INSERTION) for order_id in "AC"
    )
    route = Route("V1", 0, (stop,), starts + 12, 20)
    plan = Plan(
        "tiny", "test", ObjectiveMode.OPERATIONAL_DISTANCE, PlanStatus.FEASIBLE, (route,), others
    )
    assert check(scenario, plan) == []
    built = build_route("depot", tiny.vehicles[0], [scenario.orders[1]], PlanarCosts(scenario))
    assert built == route


@pytest.mark.parametrize(("capacity", "accepted"), [(8, True), (8 - 2e-6, False)])
def test_capacity_boundary(
    tiny: Scenario, best_tiny_plan: Plan, capacity: float, accepted: bool
) -> None:
    expected = [] if accepted else [ViolationCode.CAPACITY]
    assert codes(with_vehicles(tiny, capacity=capacity), best_tiny_plan) == expected


def test_leaving_before_the_shift(tiny: Scenario, best_tiny_plan: Plan) -> None:
    early = Route("V2", -1, (Stop("A", 5, 5, 7, 4),), 13, 12)
    plan = replace(best_tiny_plan, routes=(best_tiny_plan.routes[0], early))
    assert codes(tiny, plan) == [ViolationCode.SHIFT]


def test_order_missing(tiny: Scenario, best_tiny_plan: Plan) -> None:
    plan = replace(best_tiny_plan, routes=best_tiny_plan.routes[:1])
    [violation] = check(tiny, plan)
    assert (violation.code, violation.order_id) == (ViolationCode.ORDER_MISSING, "A")


def test_order_both_served_and_unserved(tiny: Scenario, best_tiny_plan: Plan) -> None:
    plan = replace(best_tiny_plan, unserved=(A_UNSERVED,))
    assert codes(tiny, plan) == [ViolationCode.ORDER_REPEATED]


def test_order_served_twice_in_one_route(tiny: Scenario, best_tiny_plan: Plan) -> None:
    twice = Route("V2", 0, (Stop("A", 6, 6, 8, 4), Stop("A", 8, 8, 10, 8)), 16, 12)
    plan = replace(best_tiny_plan, routes=(best_tiny_plan.routes[0], twice))
    assert codes(tiny, plan) == [ViolationCode.ORDER_REPEATED]


def test_order_served_by_two_vehicles(tiny: Scenario, best_tiny_plan: Plan) -> None:
    extended = with_vehicles(tiny, capacity=12)
    extended = replace(extended, vehicles=(*extended.vehicles, replace(tiny.vehicles[0], id="V3")))
    route = replace(best_tiny_plan.routes[1], vehicle_id="V3")
    plan = replace(best_tiny_plan, routes=(*best_tiny_plan.routes, route))
    assert codes(extended, plan) == [ViolationCode.ORDER_REPEATED]


def test_unknown_order(tiny: Scenario, best_tiny_plan: Plan) -> None:
    ghost = replace(A_UNSERVED, order_id="ghost")
    plan = replace(best_tiny_plan, unserved=(ghost,))
    assert codes(tiny, plan) == [ViolationCode.UNKNOWN_ORDER]


def test_unknown_order_in_a_route(tiny: Scenario, best_tiny_plan: Plan) -> None:
    stops = (*best_tiny_plan.routes[0].stops, Stop("ghost", 0, 0, 0, 0))
    plan = with_first_route(best_tiny_plan, stops=stops)
    assert codes(tiny, plan) == [ViolationCode.UNKNOWN_ORDER]


def test_unknown_vehicle(tiny: Scenario, best_tiny_plan: Plan) -> None:
    plan = with_first_route(best_tiny_plan, vehicle_id="V9")
    assert codes(tiny, plan) == [ViolationCode.UNKNOWN_VEHICLE]


def test_vehicle_reused(tiny: Scenario, best_tiny_plan: Plan) -> None:
    plan = with_first_route(best_tiny_plan, vehicle_id="V2")
    assert codes(tiny, plan) == [ViolationCode.VEHICLE_REUSED]


def test_empty_route(tiny: Scenario, best_tiny_plan: Plan) -> None:
    plan = replace(
        best_tiny_plan,
        routes=(best_tiny_plan.routes[0], Route("V2", 0, (), 0, 0)),
        unserved=(A_UNSERVED,),
    )
    assert codes(tiny, plan) == [ViolationCode.EMPTY_ROUTE]


def test_wrong_scenario(tiny: Scenario, best_tiny_plan: Plan) -> None:
    plan = replace(best_tiny_plan, scenario_id="other")
    assert codes(tiny, plan) == [ViolationCode.WRONG_SCENARIO]


@pytest.mark.parametrize(
    ("mode", "status", "expected"),
    [
        (
            ObjectiveMode.VEHICLES_THEN_DISTANCE,
            PlanStatus.FEASIBLE,
            [ViolationCode.INCOMPLETE_SERVICE],
        ),
        (ObjectiveMode.VEHICLES_THEN_DISTANCE, PlanStatus.NO_FEASIBLE_SOLUTION, []),
        (ObjectiveMode.OPERATIONAL_DISTANCE, PlanStatus.FEASIBLE, []),
    ],
)
def test_benchmark_plans_must_serve_everyone(
    tiny: Scenario,
    best_tiny_plan: Plan,
    mode: ObjectiveMode,
    status: PlanStatus,
    expected: list[ViolationCode],
) -> None:
    plan = replace(
        best_tiny_plan,
        routes=best_tiny_plan.routes[:1],
        unserved=(A_UNSERVED,),
        objective_mode=mode,
        status=status,
    )
    assert codes(tiny, plan) == expected


@pytest.mark.parametrize("wrong", [1, nan])
@pytest.mark.parametrize("field", ["arrival", "service_start", "departure", "cumulative_load"])
def test_misreported_stop_values(
    tiny: Scenario, best_tiny_plan: Plan, field: str, wrong: float
) -> None:
    first, second = best_tiny_plan.routes[0].stops
    changes: dict[str, Any] = {field: wrong}
    plan = with_first_route(best_tiny_plan, stops=(first, replace(second, **changes)))
    assert codes(tiny, plan) == [ViolationCode.MISREPORTED]


@pytest.mark.parametrize("field", ["depot_return", "distance"])
def test_misreported_route_values(tiny: Scenario, best_tiny_plan: Plan, field: str) -> None:
    plan = with_first_route(best_tiny_plan, **{field: 1})
    assert codes(tiny, plan) == [ViolationCode.MISREPORTED]


@pytest.mark.parametrize("blocked", [("B", "C"), ("C", "depot")])
def test_missing_path(tiny: Scenario, best_tiny_plan: Plan, blocked: tuple[str, str]) -> None:
    violations = validate_plan(tiny, best_tiny_plan, BlockedCosts(tiny, blocked))
    assert [violation.code for violation in violations] == [ViolationCode.NO_PATH]


def test_missing_path_does_not_hide_an_overload(tiny: Scenario, best_tiny_plan: Plan) -> None:
    small_fleet = with_vehicles(tiny, capacity=5)
    violations = validate_plan(small_fleet, best_tiny_plan, BlockedCosts(tiny, ("depot", "B")))
    assert [violation.code for violation in violations] == [
        ViolationCode.CAPACITY,
        ViolationCode.NO_PATH,
    ]
