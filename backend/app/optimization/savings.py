from dataclasses import replace

from app.domain.models import ObjectiveMode, Order, Route, Vehicle
from app.optimization.elimination import reduce_routes
from app.optimization.evaluation import MoveCounts, Problem, StepResult
from app.optimization.insertion import best_insertion, most_constrained_first
from app.routing.costs import Travel

Sequence = list[Order]


def clarke_wright(problem: Problem) -> StepResult:
    """Start with one route per order and join route ends, largest saving first.

    Joins keep both routes' directions, because reversing one could break its time windows. Each
    joined route must be feasible for at least one vehicle.
    """
    # Vehicles with equal limits accept the same routes, so each kind is tested once.
    kinds = list(
        {(v.capacity, v.shift_start, v.shift_end): v for v in problem.scenario.vehicles}.values()
    )
    sequence_of = {
        order.id: [order] for order in problem.scenario.orders if _fits_any(problem, kinds, [order])
    }
    route_count = len(sequence_of)
    attempted = accepted = 0
    for saving, before_id, after_id in _savings(problem, list(sequence_of)):
        # A join that saves nothing is only useful for reducing the number of vehicles.
        if (
            saving <= 0
            and problem.mode is not ObjectiveMode.VEHICLES_THEN_DISTANCE
            and route_count <= len(problem.scenario.vehicles)
        ):
            break
        first, second = sequence_of[before_id], sequence_of[after_id]
        if first is second or first[-1].id != before_id or second[0].id != after_id:
            continue
        attempted += 1
        joined = [*first, *second]
        if _fits_any(problem, kinds, joined):
            accepted += 1
            route_count -= 1
            for order in joined:
                sequence_of[order.id] = joined

    sequences = list({id(sequence): sequence for sequence in sequence_of.values()}.values())
    if len(sequences) > len(problem.scenario.vehicles):
        sequences = _reduce_to_fleet_size(problem, kinds, sequences)
    routes = _assign_vehicles(problem, sequences)
    return StepResult(routes, MoveCounts(attempted, accepted))


def _savings(problem: Problem, order_ids: list[str]) -> list[tuple[float, str, str]]:
    """List what each directed join avoids: two depot legs, replaced by one direct leg."""
    depot_id = problem.scenario.depot.id
    between = problem.costs.between

    def leg_cost(travel: Travel) -> float:
        if problem.mode is ObjectiveMode.OPERATIONAL_DURATION:
            return travel.duration
        return travel.distance

    savings: list[tuple[float, str, str]] = []
    for before_id in order_ids:
        to_depot = between(before_id, depot_id)
        for after_id in order_ids:
            from_depot, direct = between(depot_id, after_id), between(before_id, after_id)
            if before_id != after_id and to_depot and from_depot and direct:
                saving = leg_cost(to_depot) + leg_cost(from_depot) - leg_cost(direct)
                savings.append((saving, before_id, after_id))
    return sorted(savings, key=lambda item: (-item[0], item[1], item[2]))


def _fits_any(problem: Problem, vehicles: list[Vehicle], sequence: Sequence) -> bool:
    return any(problem.build(vehicle, sequence) for vehicle in vehicles)


def _reduce_to_fleet_size(
    problem: Problem, kinds: list[Vehicle], sequences: list[Sequence]
) -> list[Sequence]:
    """Eliminate surplus routes, pretending meanwhile that each has a vehicle of its own."""
    smallest_first = sorted(kinds, key=lambda vehicle: vehicle.capacity)
    routes: list[Route] = []
    vehicles: list[Vehicle] = []
    for index, sequence in enumerate(sequences):
        for kind in smallest_first:
            vehicle = replace(kind, id=f"surplus-{index}")
            if route := problem.build(vehicle, sequence):
                routes.append(route)
                vehicles.append(vehicle)
                break
    enlarged = Problem(
        replace(problem.scenario, vehicles=tuple(vehicles)), problem.costs, problem.mode
    )
    target = len(problem.scenario.vehicles)
    reduced = reduce_routes(enlarged, routes, at_any_cost=True, target=target)
    return [enlarged.orders_on(route) for route in reduced.routes]


def _assign_vehicles(problem: Problem, sequences: list[Sequence]) -> list[Route]:
    """Give the fullest sequences vehicles first, then insert orders left without one.

    Each sequence takes the smallest vehicle that fits, keeping larger ones for later sequences.
    """
    sequences = sorted(
        sequences, key=lambda s: (-len(s), -sum(order.demand for order in s), s[0].id)
    )
    smallest_first = sorted(problem.scenario.vehicles, key=lambda vehicle: vehicle.capacity)
    routes: dict[str, Route] = {}
    leftover: list[Order] = []
    for sequence in sequences:
        free = (vehicle for vehicle in smallest_first if vehicle.id not in routes)
        fitted = (route for vehicle in free if (route := problem.build(vehicle, sequence)))
        if route := next(fitted, None):
            routes[route.vehicle_id] = route
        else:
            leftover += sequence
    for order in sorted(leftover, key=most_constrained_first):
        if route := best_insertion(problem, routes, order):
            routes[route.vehicle_id] = route
    return [routes[vehicle.id] for vehicle in problem.scenario.vehicles if vehicle.id in routes]
