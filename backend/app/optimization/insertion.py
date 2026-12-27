from collections.abc import Mapping

from app.domain.models import ObjectiveMode, Order, Route
from app.optimization.evaluation import Problem


def most_constrained_first(order: Order) -> tuple[float, float, str]:
    """Sort key: narrowest time window, then largest demand, then ID."""
    return (order.window_end - order.window_start, -order.demand, order.id)


def best_insertion(
    problem: Problem,
    routes: Mapping[str, Route],
    order: Order,
    *,
    may_open_vehicle: bool = True,
) -> Route | None:
    """Return the route that serves the order at the lowest added cost, if any can.

    `routes` maps vehicle IDs to current routes. Unused vehicles are considered too, unless
    `may_open_vehicle` is false. When the goal is to use fewer vehicles they are a last resort.
    Ties go to the earliest vehicle and stop.
    """
    vehicles_first = problem.mode is ObjectiveMode.VEHICLES_THEN_DISTANCE
    best: tuple[tuple[bool, float], Route] | None = None
    for vehicle in problem.scenario.vehicles:
        current = routes.get(vehicle.id)
        if current is None and not may_open_vehicle:
            continue
        sequence = problem.orders_on(current) if current else []
        current_cost = problem.cost(current) if current else 0.0
        for position in range(len(sequence) + 1):
            candidate = problem.build(vehicle, [*sequence[:position], order, *sequence[position:]])
            if candidate is None:
                continue
            opens_vehicle = vehicles_first and current is None
            rank = (opens_vehicle, problem.cost(candidate) - current_cost)
            if best is None or rank < best[0]:
                best = (rank, candidate)
    return best[1] if best else None
