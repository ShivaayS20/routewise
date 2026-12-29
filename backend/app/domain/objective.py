from dataclasses import dataclass

from app.domain.models import ObjectiveMode, Plan, Route, Scenario


@dataclass(frozen=True, slots=True)
class Objective:
    served_orders: int
    unserved_orders: int
    vehicles_used: int
    distance: float
    duration: float

    def key(self, mode: ObjectiveMode) -> tuple[float, ...]:
        """Return a tuple to compare lexicographically; smaller is better."""
        if mode is ObjectiveMode.VEHICLES_THEN_DISTANCE:
            return (self.unserved_orders, self.vehicles_used, self.distance)
        if mode is ObjectiveMode.OPERATIONAL_DISTANCE:
            return (self.unserved_orders, self.distance)
        return (self.unserved_orders, self.duration)


def measure(plan: Plan) -> Objective:
    return Objective(
        served_orders=sum(len(route.stops) for route in plan.routes),
        unserved_orders=len(plan.unserved),
        vehicles_used=len(plan.routes),
        distance=sum(route.distance for route in plan.routes),
        duration=sum(route_duration(route) for route in plan.routes),
    )


@dataclass(frozen=True, slots=True)
class LoadSummary:
    """`utilisation` is the share of the used vehicles' capacity that is filled at the depot."""

    served_demand: float
    unserved_demand: float
    utilisation: float


def measure_load(scenario: Scenario, plan: Plan) -> LoadSummary:
    demand = {order.id: order.demand for order in scenario.orders}
    capacity = {vehicle.id: vehicle.capacity for vehicle in scenario.vehicles}
    served = sum(demand[stop.order_id] for route in plan.routes for stop in route.stops)
    available = sum(capacity[route.vehicle_id] for route in plan.routes)
    return LoadSummary(
        served_demand=served,
        unserved_demand=sum(demand[order.order_id] for order in plan.unserved),
        utilisation=served / available if available else 0,
    )


def route_duration(route: Route) -> float:
    return route.depot_return - route.depot_departure


def route_cost(route: Route, mode: ObjectiveMode) -> float:
    """Return the part of the objective that reordering a route's stops can change."""
    if mode is ObjectiveMode.OPERATIONAL_DURATION:
        return route_duration(route)
    return route.distance


@dataclass(frozen=True, slots=True)
class RouteSummary:
    """`duration` runs from leaving the depot to returning. `waiting` is time before windows open.

    `utilisation` is the share of the vehicle's capacity that is used.
    """

    vehicle_id: str
    duration: float
    waiting: float
    load: float
    utilisation: float


def summarise_routes(scenario: Scenario, plan: Plan) -> tuple[RouteSummary, ...]:
    """Summarise every route, in the plan's order."""
    capacity = {vehicle.id: vehicle.capacity for vehicle in scenario.vehicles}
    demand = {order.id: order.demand for order in scenario.orders}
    summaries = []
    for route in plan.routes:
        load = sum(demand[stop.order_id] for stop in route.stops)
        summaries.append(
            RouteSummary(
                vehicle_id=route.vehicle_id,
                duration=route_duration(route),
                waiting=sum(stop.service_start - stop.arrival for stop in route.stops),
                load=load,
                utilisation=load / capacity[route.vehicle_id],
            )
        )
    return tuple(summaries)
