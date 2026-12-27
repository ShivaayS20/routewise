"""Local search that moves one order, or a short run of orders, within or between routes."""

from dataclasses import dataclass
from math import inf

from app.domain.models import ObjectiveMode, Order, Route, Vehicle
from app.domain.plan_validation import TOLERANCE
from app.optimization.evaluation import MoveCounts, Problem, StepResult


@dataclass(frozen=True, slots=True)
class Move:
    """New routes for the vehicles a move touches, with None for a vehicle left empty.

    `change` is the change in (vehicles used, cost), compared in that order. The vehicle part is
    always 0 when the goal ignores the number of vehicles.
    """

    change: tuple[int, float]
    routes: dict[str, Route | None]


def relocate(problem: Problem, routes: list[Route]) -> StepResult:
    """Move single orders until no move improves the plan."""
    return _move_segments(problem, routes, lengths=(1,))


def or_opt(problem: Problem, routes: list[Route]) -> StepResult:
    """Move runs of two or three consecutive orders until no move improves the plan."""
    return _move_segments(problem, routes, lengths=(2, 3))


def _move_segments(problem: Problem, routes: list[Route], lengths: tuple[int, ...]) -> StepResult:
    """Repeatedly apply the best move, taking the earliest vehicles and stops when tied.

    The best move for each pair of vehicles is kept until one of the two routes changes.
    """
    current = {route.vehicle_id: route for route in routes}
    best_by_pair: dict[tuple[str, str], Move | None] = {}
    attempted = accepted = 0
    while True:
        targets = _target_vehicles(problem, current)
        moves: list[Move] = []
        for source in (vehicle for vehicle in targets if vehicle.id in current):
            for target in targets:
                pair = (source.id, target.id)
                if pair not in best_by_pair:
                    best_by_pair[pair], tried = _best_move(
                        problem, current[source.id], current.get(target.id), target, lengths
                    )
                    attempted += tried
                if move := best_by_pair[pair]:
                    moves.append(move)
        # The margin stops rounding noise from accepting moves for ever.
        best = min(moves, key=lambda move: move.change, default=None)
        if best is None or best.change >= (0, -TOLERANCE):
            break
        accepted += 1
        for vehicle_id, route in best.routes.items():
            if route:
                current[vehicle_id] = route
            else:
                del current[vehicle_id]
        best_by_pair = {
            pair: move for pair, move in best_by_pair.items() if best.routes.keys().isdisjoint(pair)
        }
    ordered = [current[v.id] for v in problem.scenario.vehicles if v.id in current]
    return StepResult(ordered, MoveCounts(attempted, accepted))


def _target_vehicles(problem: Problem, current: dict[str, Route]) -> list[Vehicle]:
    """List used vehicles, plus one unused vehicle of each kind if using it could be worthwhile."""
    may_open = problem.mode is not ObjectiveMode.VEHICLES_THEN_DISTANCE
    unused_kinds: set[tuple[float, float, float]] = set()
    targets: list[Vehicle] = []
    for vehicle in problem.scenario.vehicles:
        kind = (vehicle.capacity, vehicle.shift_start, vehicle.shift_end)
        if vehicle.id in current:
            targets.append(vehicle)
        elif may_open and kind not in unused_kinds:
            unused_kinds.add(kind)
            targets.append(vehicle)
    return targets


def _best_move(
    problem: Problem,
    source: Route,
    target: Route | None,
    target_vehicle: Vehicle,
    lengths: tuple[int, ...],
) -> tuple[Move | None, int]:
    """Find the best improving move from one route to another, or within one route."""
    vehicles_first = problem.mode is ObjectiveMode.VEHICLES_THEN_DISTANCE
    source_vehicle = problem.vehicle_of(source)
    source_orders = problem.orders_on(source)
    within_route = target is source
    cost_before = problem.cost(source)
    if target and not within_route:
        cost_before += problem.cost(target)
    receiver = Receiver(problem, target_vehicle, target)

    best: Move | None = None
    limit = (0, -TOLERANCE)
    attempted = 0
    for length in lengths:
        for start in range(len(source_orders) - length + 1):
            segment = source_orders[start : start + length]
            rest = [*source_orders[:start], *source_orders[start + length :]]
            shortened = problem.build(source_vehicle, rest) if rest else None
            if rest and shortened is None:
                continue
            if within_route:
                receiver = Receiver(problem, source_vehicle, shortened)
            vehicle_change = -1 if vehicles_first and not rest and not within_route else 0
            other_cost = problem.cost(shortened) if shortened and not within_route else 0.0
            for position in range(len(receiver.orders) + 1):
                if within_route and position == start:
                    continue
                attempted += 1
                needed = limit[1] if vehicle_change == limit[0] else inf
                extended = receiver.insert(segment, position, needed + cost_before - other_cost)
                if extended is None:
                    continue
                change = (vehicle_change, problem.cost(extended) + other_cost - cost_before)
                if change < limit:
                    limit = change
                    changed: dict[str, Route | None] = {target_vehicle.id: extended}
                    if not within_route:
                        changed[source_vehicle.id] = shortened
                    best = Move(change, changed)
    return best, attempted


class Receiver:
    """A route that may take in a segment, able to refuse most hopeless ones without a rebuild.

    For each stop it knows the latest service start that keeps the rest of the route on time. A
    segment can be inserted before a stop only if the vehicle still reaches it by then. Accepted
    insertions are always built and checked in full.
    """

    def __init__(self, problem: Problem, vehicle: Vehicle, route: Route | None) -> None:
        self.orders = problem.orders_on(route) if route else []
        self._problem = problem
        self._vehicle = vehicle
        self._distance = route.distance if route else 0.0
        self._load = sum(order.demand for order in self.orders)
        self._departures = [vehicle.shift_start]
        if route:
            self._departures += [stop.departure for stop in route.stops]
        depot_id = problem.scenario.depot.id
        self._places = [depot_id, *(order.id for order in self.orders), depot_id]
        latest = vehicle.shift_end
        self._latest_starts = [latest]
        for index in range(len(self.orders) - 1, -1, -1):
            order = self.orders[index]
            travel = problem.costs.between(order.id, self._places[index + 2])
            assert travel is not None, "a built route has a path for every leg"
            latest = min(order.window_end, latest - travel.duration - order.service_duration)
            self._latest_starts.insert(0, latest)

    def insert(self, segment: list[Order], position: int, cost_limit: float) -> Route | None:
        """Return the route with the segment inserted, or None if infeasible or over the limit."""
        # Twice the tolerance, so that rounding never refuses what the full check would accept.
        margin = 2 * TOLERANCE
        if self._load + sum(order.demand for order in segment) > self._vehicle.capacity + margin:
            return None
        between = self._problem.costs.between
        place, following = self._places[position], self._places[position + 1]
        clock = self._departures[position]
        distance = self._distance
        if self.orders:
            replaced = between(place, following)
            distance -= replaced.distance if replaced else 0.0
        for order in segment:
            travel = between(place, order.id)
            if travel is None:
                return None
            start = max(clock + travel.duration, order.window_start)
            if start > order.window_end + margin:
                return None
            clock = start + order.service_duration
            distance += travel.distance
            place = order.id
        travel = between(place, following)
        if travel is None or clock + travel.duration > self._latest_starts[position] + margin:
            return None
        distance += travel.distance
        by_distance = self._problem.mode is not ObjectiveMode.OPERATIONAL_DURATION
        if by_distance and distance > cost_limit + margin:
            return None
        return self._problem.build(
            self._vehicle, [*self.orders[:position], *segment, *self.orders[position:]]
        )
