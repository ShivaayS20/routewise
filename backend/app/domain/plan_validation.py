"""Independent plan checks. Shares no schedule code with the solvers, so it can catch their bugs."""

from collections import Counter
from collections.abc import Iterator
from dataclasses import dataclass
from enum import StrEnum

from app.domain.models import ObjectiveMode, Order, Plan, PlanStatus, Route, Scenario, Vehicle
from app.routing.costs import TravelCosts

TOLERANCE = 1e-6


class ViolationCode(StrEnum):
    WRONG_SCENARIO = "wrong_scenario"
    UNKNOWN_VEHICLE = "unknown_vehicle"
    VEHICLE_REUSED = "vehicle_reused"
    EMPTY_ROUTE = "empty_route"
    UNKNOWN_ORDER = "unknown_order"
    ORDER_REPEATED = "order_repeated"
    ORDER_MISSING = "order_missing"
    INCOMPLETE_SERVICE = "incomplete_service"
    NO_PATH = "no_path"
    CAPACITY = "capacity"
    TIME_WINDOW = "time_window"
    SHIFT = "shift"
    MISREPORTED = "misreported"


@dataclass(frozen=True, slots=True)
class Violation:
    code: ViolationCode
    message: str
    vehicle_id: str | None = None
    order_id: str | None = None


def validate_plan(scenario: Scenario, plan: Plan, costs: TravelCosts) -> list[Violation]:
    """Return every broken constraint and every reported value that does not match."""
    if plan.scenario_id != scenario.id:
        message = f"plan is for scenario {plan.scenario_id}, not {scenario.id}"
        return [Violation(ViolationCode.WRONG_SCENARIO, message)]

    violations = [*_assignment_violations(scenario, plan)]
    vehicles = {vehicle.id: vehicle for vehicle in scenario.vehicles}
    orders = {order.id: order for order in scenario.orders}
    for route in plan.routes:
        vehicle = vehicles.get(route.vehicle_id)
        if vehicle and route.stops and all(stop.order_id in orders for stop in route.stops):
            violations += _route_violations(scenario.depot.id, route, vehicle, orders, costs)
    return violations


def _assignment_violations(scenario: Scenario, plan: Plan) -> Iterator[Violation]:
    known_vehicles = {vehicle.id for vehicle in scenario.vehicles}
    for vehicle_id, count in Counter(route.vehicle_id for route in plan.routes).items():
        if vehicle_id not in known_vehicles:
            message = f"vehicle {vehicle_id} is not in the scenario"
            yield Violation(ViolationCode.UNKNOWN_VEHICLE, message, vehicle_id)
        if count > 1:
            message = f"vehicle {vehicle_id} has {count} routes"
            yield Violation(ViolationCode.VEHICLE_REUSED, message, vehicle_id)
    for route in plan.routes:
        if not route.stops:
            message = f"vehicle {route.vehicle_id} has a route with no stops"
            yield Violation(ViolationCode.EMPTY_ROUTE, message, route.vehicle_id)

    mentions = Counter(stop.order_id for route in plan.routes for stop in route.stops)
    mentions.update(unserved.order_id for unserved in plan.unserved)
    known_orders = [order.id for order in scenario.orders]
    for order_id, count in mentions.items():
        if order_id not in known_orders:
            message = f"order {order_id} is not in the scenario"
            yield Violation(ViolationCode.UNKNOWN_ORDER, message, order_id=order_id)
        if count > 1:
            message = f"order {order_id} is served or listed as unserved {count} times in total"
            yield Violation(ViolationCode.ORDER_REPEATED, message, order_id=order_id)
    for order_id in known_orders:
        if order_id not in mentions:
            message = f"order {order_id} is neither served nor listed as unserved"
            yield Violation(ViolationCode.ORDER_MISSING, message, order_id=order_id)

    if (
        plan.unserved
        and plan.objective_mode is ObjectiveMode.VEHICLES_THEN_DISTANCE
        and plan.status is not PlanStatus.NO_FEASIBLE_SOLUTION
    ):
        message = f"benchmark plan is reported as {plan.status} but leaves orders unserved"
        yield Violation(ViolationCode.INCOMPLETE_SERVICE, message)


def _route_violations(
    depot_id: str,
    route: Route,
    vehicle: Vehicle,
    orders: dict[str, Order],
    costs: TravelCosts,
) -> Iterator[Violation]:
    def violation(code: ViolationCode, message: str, order_id: str | None = None) -> Violation:
        return Violation(code, f"vehicle {vehicle.id}: {message}", vehicle.id, order_id)

    def misreported(
        label: str, reported: float, actual: float, order_id: str | None = None
    ) -> Iterator[Violation]:
        # Written as "not <=" so that a reported NaN fails.
        if not abs(reported - actual) <= TOLERANCE:
            message = f"{label} reported as {reported:g}, recomputed as {actual:g}"
            yield violation(ViolationCode.MISREPORTED, message, order_id)

    if not route.depot_departure >= vehicle.shift_start - TOLERANCE:
        message = f"leaves at {route.depot_departure:g}, before shift start {vehicle.shift_start:g}"
        yield violation(ViolationCode.SHIFT, message)

    total_load = sum(orders[stop.order_id].demand for stop in route.stops)
    if total_load > vehicle.capacity + TOLERANCE:
        message = f"load {total_load:g} exceeds capacity {vehicle.capacity:g}"
        yield violation(ViolationCode.CAPACITY, message)

    clock = route.depot_departure
    distance = 0.0
    load = 0.0
    position = depot_id
    for stop in route.stops:
        order = orders[stop.order_id]
        travel = costs.between(position, order.id)
        if travel is None:
            message = f"no path from {position} to {order.id}"
            yield violation(ViolationCode.NO_PATH, message, order.id)
            return
        arrival = clock + travel.duration
        service_start = max(arrival, order.window_start)
        clock = service_start + order.service_duration
        distance += travel.distance
        load += order.demand
        position = order.id

        if service_start > order.window_end + TOLERANCE:
            message = (
                f"order {order.id} starts at {service_start:g}, "
                f"after its window closes at {order.window_end:g}"
            )
            yield violation(ViolationCode.TIME_WINDOW, message, order.id)
        for label, reported, actual in (
            ("arrival", stop.arrival, arrival),
            ("service start", stop.service_start, service_start),
            ("departure", stop.departure, clock),
            ("cumulative load", stop.cumulative_load, load),
        ):
            yield from misreported(f"order {order.id} {label}", reported, actual, order.id)

    travel = costs.between(position, depot_id)
    if travel is None:
        yield violation(ViolationCode.NO_PATH, f"no path from {position} to {depot_id}")
        return
    depot_return = clock + travel.duration
    if depot_return > vehicle.shift_end + TOLERANCE:
        message = f"returns at {depot_return:g}, after shift end {vehicle.shift_end:g}"
        yield violation(ViolationCode.SHIFT, message)
    yield from misreported("depot return", route.depot_return, depot_return)
    yield from misreported("distance", route.distance, distance + travel.distance)
