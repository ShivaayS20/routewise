from dataclasses import dataclass

from app.domain.models import ObjectiveMode, Plan, Route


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


def route_duration(route: Route) -> float:
    return route.depot_return - route.depot_departure


def route_cost(route: Route, mode: ObjectiveMode) -> float:
    """Return the part of the objective that reordering a route's stops can change."""
    if mode is ObjectiveMode.OPERATIONAL_DURATION:
        return route_duration(route)
    return route.distance
