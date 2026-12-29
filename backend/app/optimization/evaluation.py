"""Route building and plan assembly shared by every solver."""

from collections.abc import Iterable, Sequence
from dataclasses import dataclass

from app.domain.models import (
    ObjectiveMode,
    Order,
    Plan,
    PlanStatus,
    Route,
    Scenario,
    Stop,
    UnservedOrder,
    UnservedReason,
    Vehicle,
)
from app.domain.objective import route_cost
from app.domain.plan_validation import TOLERANCE
from app.routing.costs import TravelCosts


def build_route(
    depot_id: str, vehicle: Vehicle, orders: Sequence[Order], costs: TravelCosts
) -> Route | UnservedReason:
    """Schedule the orders in sequence, or return the first constraint that fails."""
    if sum(order.demand for order in orders) > vehicle.capacity + TOLERANCE:
        return UnservedReason.CAPACITY

    stops: list[Stop] = []
    clock = vehicle.shift_start
    distance = 0.0
    load = 0.0
    position = depot_id
    for order in orders:
        travel = costs.between(position, order.id)
        if travel is None:
            return UnservedReason.UNREACHABLE
        arrival = clock + travel.duration
        service_start = max(arrival, order.window_start)
        if service_start > order.window_end + TOLERANCE:
            return UnservedReason.TIME_WINDOW
        clock = service_start + order.service_duration
        distance += travel.distance
        load += order.demand
        position = order.id
        stops.append(Stop(order.id, arrival, service_start, clock, load))

    travel = costs.between(position, depot_id)
    if travel is None:
        return UnservedReason.UNREACHABLE
    depot_return = clock + travel.duration
    if depot_return > vehicle.shift_end + TOLERANCE:
        return UnservedReason.SHIFT
    return Route(
        vehicle.id, vehicle.shift_start, tuple(stops), depot_return, distance + travel.distance
    )


class Problem:
    """Everything a solver step needs to build and compare routes."""

    def __init__(self, scenario: Scenario, costs: TravelCosts, mode: ObjectiveMode) -> None:
        self.scenario = scenario
        self.costs = costs
        self.mode = mode
        self._orders = {order.id: order for order in scenario.orders}
        self._vehicles = {vehicle.id: vehicle for vehicle in scenario.vehicles}

    def build(self, vehicle: Vehicle, orders: Sequence[Order]) -> Route | None:
        route = build_route(self.scenario.depot.id, vehicle, orders, self.costs)
        return route if isinstance(route, Route) else None

    def orders_on(self, route: Route) -> list[Order]:
        return [self._orders[stop.order_id] for stop in route.stops]

    def vehicle_of(self, route: Route) -> Vehicle:
        return self._vehicles[route.vehicle_id]

    def cost(self, route: Route) -> float:
        return route_cost(route, self.mode)


@dataclass(frozen=True, slots=True)
class MoveCounts:
    attempted: int
    accepted: int


@dataclass(frozen=True, slots=True)
class OperatorUse:
    """How often an adaptive search used an operator, and how likely it was at the end."""

    name: str
    used: int
    weight: float


@dataclass(frozen=True, slots=True)
class StepResult:
    routes: list[Route]
    moves: MoveCounts | None = None
    operators: tuple[OperatorUse, ...] = ()


def assemble_plan(
    scenario: Scenario,
    algorithm: str,
    objective_mode: ObjectiveMode,
    routes: Iterable[Route],
    costs: TravelCosts,
) -> Plan:
    """Combine non-empty routes into a plan and explain every order they leave out."""
    routes = tuple(routes)
    served = {stop.order_id for route in routes for stop in route.stops}
    unserved = tuple(
        UnservedOrder(order.id, _unserved_reason(scenario, order, costs))
        for order in scenario.orders
        if order.id not in served
    )
    must_serve_all = objective_mode is ObjectiveMode.VEHICLES_THEN_DISTANCE
    failed = not routes or (must_serve_all and unserved)
    return Plan(
        scenario_id=scenario.id,
        algorithm=algorithm,
        objective_mode=objective_mode,
        status=PlanStatus.NO_FEASIBLE_SOLUTION if failed else PlanStatus.FEASIBLE,
        routes=routes,
        unserved=unserved,
    )


def _unserved_reason(scenario: Scenario, order: Order, costs: TravelCosts) -> UnservedReason:
    """Name what stops the order even on an otherwise empty vehicle, if anything does."""
    if not costs.is_located(order.id):
        return UnservedReason.INVALID_COORDINATE
    reason = UnservedReason.CAPACITY
    for vehicle in scenario.vehicles:
        result = build_route(scenario.depot.id, vehicle, [order], costs)
        if isinstance(result, Route):
            return UnservedReason.NO_FEASIBLE_INSERTION
        if reason is UnservedReason.CAPACITY:
            reason = result
    return reason


@dataclass(frozen=True, slots=True)
class UnservedDetail:
    """The fleet's best figures for an unserved order, if vehicles had nothing else to deliver.

    Times are null when no road path exists. `earliest_return` is null when no return path exists.
    """

    order_id: str
    largest_capacity: float
    latest_shift_end: float
    earliest_arrival: float | None
    earliest_return: float | None


def explain_unserved(
    scenario: Scenario, plan: Plan, costs: TravelCosts
) -> tuple[UnservedDetail, ...]:
    """Give the figures behind each unserved order's reason, in the plan's order."""
    orders = {order.id: order for order in scenario.orders}
    return tuple(_explain(scenario, orders[u.order_id], costs) for u in plan.unserved)


def _explain(scenario: Scenario, order: Order, costs: TravelCosts) -> UnservedDetail:
    vehicles = scenario.vehicles
    arrival = back = None
    if costs.is_located(order.id):
        out = costs.between(scenario.depot.id, order.id)
        home = costs.between(order.id, scenario.depot.id)
        if out:
            arrival = min(vehicle.shift_start for vehicle in vehicles) + out.duration
        if arrival is not None and home:
            back = max(arrival, order.window_start) + order.service_duration + home.duration
    return UnservedDetail(
        order_id=order.id,
        largest_capacity=max(vehicle.capacity for vehicle in vehicles),
        latest_shift_end=max(vehicle.shift_end for vehicle in vehicles),
        earliest_arrival=arrival,
        earliest_return=back,
    )
