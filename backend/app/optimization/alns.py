"""Adaptive large neighbourhood search: repeatedly remove some orders and put them back better.

Every random choice comes from one seeded generator and the search stops after a fixed number of
rounds, so the same settings always give the same plan.
"""

from collections.abc import Callable
from dataclasses import dataclass
from itertools import pairwise
from math import exp, inf, log
from random import Random

from app.domain.models import ObjectiveMode, Route
from app.optimization.evaluation import MoveCounts, OperatorUse, Problem, StepResult

# Absorbs rounding only. The full check on the finished routes allows more than this.
MARGIN = 1e-9


@dataclass(frozen=True, slots=True)
class SearchSettings:
    """All settings of the search. A round removes some orders and reinserts them.

    `fleet_rounds` limits each attempt to use one vehicle fewer, when that is the goal. A plan that
    is worse by `start_worsening` is first accepted half the time, and by the end the same is true
    of `end_worsening`. Both are shares of the plan's cost.
    """

    seed: int = 1
    rounds: int = 1500
    fleet_rounds: int = 1000
    min_removed: int = 4
    max_removed: int = 45
    max_removed_share: float = 0.45
    start_worsening: float = 0.02
    end_worsening: float = 0.0005
    segment: int = 100
    reaction: float = 0.2


# What an operator pair earns for a new best plan, a better plan and an accepted worse plan.
REWARDS = (10.0, 4.0, 2.0)
LOWEST_WEIGHT = 0.1


class Tour:
    """One vehicle's stops, with what is needed to price an insertion in constant time.

    Stops are numbered from 1 and 0 is the depot, which also starts and ends `stops`.
    """

    __slots__ = (
        "cost",
        "departures",
        "latest",
        "load",
        "on_time",
        "push",
        "returns",
        "stops",
        "vehicle",
    )

    def __init__(self, network: "Network", vehicle: int, stops: list[int]) -> None:
        travel, opens, closes, service = (
            network.duration,
            network.opens,
            network.closes,
            network.service,
        )
        shift_start, shift_end = network.shifts[vehicle]
        self.vehicle = vehicle
        self.stops = stops
        self.load = sum(network.demand[stop] for stop in stops)
        clock = shift_start
        self.departures = [clock]
        previous = 0
        for stop in stops[1:-1]:
            clock = max(clock + travel[previous][stop], opens[stop]) + service[stop]
            self.departures.append(clock)
            previous = stop
        finish = clock + travel[previous][0]

        # `latest[i]` is the latest arrival at stop i that keeps the rest on time. Arriving there at
        # time t means returning at max(t + push[i], returns[i]).
        size = len(stops)
        self.latest = [shift_end] * size
        self.push = [0.0] * size
        self.returns = [shift_start] * size
        for i in range(size - 2, 0, -1):
            stop, following = stops[i], stops[i + 1]
            leg = service[stop] + travel[stop][following]
            self.latest[i] = min(closes[stop], self.latest[i + 1] - leg)
            self.push[i] = leg + self.push[i + 1]
            self.returns[i] = max(opens[stop] + self.push[i], self.returns[i + 1])
        self.on_time = shift_start + travel[0][stops[1]] <= self.latest[1] + MARGIN
        if network.by_duration:
            self.cost = finish - shift_start
        else:
            self.cost = sum(network.distance[a][b] for a, b in pairwise(stops))


class Network:
    """The problem as plain lists, which Python reads much faster than objects."""

    def __init__(self, problem: Problem) -> None:
        scenario = problem.scenario
        self.orders = scenario.orders
        self.number = {order.id: index for index, order in enumerate(scenario.orders, start=1)}
        places = [scenario.depot.id, *self.number]
        legs = [[problem.costs.between(a, b) for b in places] for a in places]
        self.distance = [[leg.distance if leg else inf for leg in row] for row in legs]
        self.duration = [[leg.duration if leg else inf for leg in row] for row in legs]
        self.demand = [0.0, *(order.demand for order in scenario.orders)]
        self.opens = [0.0, *(order.window_start for order in scenario.orders)]
        self.closes = [inf, *(order.window_end for order in scenario.orders)]
        self.service = [0.0, *(order.service_duration for order in scenario.orders)]
        self.capacity = [vehicle.capacity for vehicle in scenario.vehicles]
        self.shifts = [(v.shift_start, v.shift_end) for v in scenario.vehicles]
        self.by_duration = problem.mode is ObjectiveMode.OPERATIONAL_DURATION
        self.leg_cost = self.duration if self.by_duration else self.distance

    def best_place(self, tour: Tour, stop: int) -> tuple[float, int] | None:
        """Return the lowest added cost of a stop on a tour and the position that gives it."""
        if tour.load + self.demand[stop] > self.capacity[tour.vehicle] + MARGIN:
            return None
        durations, distances, by_duration = self.duration, self.distance, self.by_duration
        opens, closes, service = self.opens[stop], self.closes[stop] + MARGIN, self.service[stop]
        from_stop, distance_from = durations[stop], distances[stop]
        stops, latest = tour.stops, tour.latest
        best, best_position = inf, 0
        previous = 0
        for position, clock in enumerate(tour.departures, start=1):
            if clock > closes:
                break
            following = stops[position]
            start = clock + durations[previous][stop]
            if start < opens:
                start = opens
            if start <= closes:
                arrival = start + service + from_stop[following]
                if arrival <= latest[position] + MARGIN:
                    if by_duration:
                        finish = max(arrival + tour.push[position], tour.returns[position])
                        added = finish - self.shifts[tour.vehicle][0] - tour.cost
                    else:
                        row = distances[previous]
                        added = row[stop] + distance_from[following] - row[following]
                    if added < best:
                        best, best_position = added, position
            previous = following
        return (best, best_position) if best_position else None


@dataclass(slots=True)
class Solution:
    """`left_out` holds the stops that no tour serves. Tours are replaced, never changed."""

    tours: dict[int, Tour]
    left_out: list[int]


Destroy = Callable[["Search", Solution, int], list[int]]
Repair = Callable[["Search", Solution, int], None]


class Search:
    def __init__(
        self,
        problem: Problem,
        settings: SearchSettings,
        report: Callable[[float], None] = lambda _: None,
    ) -> None:
        self.settings = settings
        self.report = report
        self.network = Network(problem)
        self.rng = Random(settings.seed)
        self.fewer_vehicles = problem.mode is ObjectiveMode.VEHICLES_THEN_DISTANCE
        self.attempted = self.accepted = 0
        self.used = {name: 0 for name in (*DESTROY, *REPAIR)}
        self.weights = {name: 1.0 for name in (*DESTROY, *REPAIR)}
        kinds: dict[tuple[float, float, float], int] = {}
        self.kind = [
            kinds.setdefault((capacity, *shift), len(kinds))
            for capacity, shift in zip(self.network.capacity, self.network.shifts, strict=True)
        ]
        self.leg_scale = max(
            (leg for row in self.network.leg_cost for leg in row if leg < inf), default=0
        )

    def run(self, solution: Solution) -> Solution:
        fleet = len(self.network.capacity)
        if self.fewer_vehicles:
            while len(solution.tours) > 1 and not solution.left_out:
                smaller = self._without_smallest_tour(solution)
                attempt = self.improve(
                    smaller, len(smaller.tours), self.settings.fleet_rounds, stop_when_complete=True
                )
                if attempt.left_out:
                    break
                solution = attempt
            if not solution.left_out:
                fleet = len(solution.tours)
        return self.improve(solution, fleet, self.settings.rounds)

    def improve(
        self, start: Solution, fleet: int, rounds: int, *, stop_when_complete: bool = False
    ) -> Solution:
        """Search with at most `fleet` vehicles and return the best solution found."""
        settings, rng = self.settings, self.rng
        current = best = start
        # Leaving out an order costs as much as a long detour while making room for it is the aim,
        # and otherwise more than any plan.
        base = self.cost(start)
        if stop_when_complete:
            penalty = base * 0.1
        else:
            penalty = self.leg_scale * 2 * (len(self.network.demand) + 1) + base
        current_value = best_value = base + penalty * len(start.left_out)
        orders = len(self.network.orders)
        most = max(1, min(settings.max_removed, int(orders * settings.max_removed_share)))
        least = min(settings.min_removed, most)
        first, last = (
            share * base / log(2) for share in (settings.start_worsening, settings.end_worsening)
        )
        scores = {name: [0.0, 0] for name in self.weights}

        for index in range(rounds):
            self.report(0.0 if stop_when_complete else index / rounds)
            destroy = self._choose(DESTROY)
            repair = self._choose(REPAIR)
            candidate = Solution(dict(current.tours), list(current.left_out))
            removed = DESTROY[destroy](self, candidate, rng.randint(least, most))
            self._remove(candidate, removed)
            REPAIR[repair](self, candidate, fleet)
            self.attempted += 1
            value = self.cost(candidate) + penalty * len(candidate.left_out)
            temperature = first * (last / first) ** (index / rounds) if first > 0 else 0.0

            reward = 0.0
            change = value - current_value
            if value < best_value - MARGIN:
                best, best_value, reward = candidate, value, REWARDS[0]
            elif change < -MARGIN:
                reward = REWARDS[1]
            if change <= 0 or (temperature > 0 and rng.random() < exp(-change / temperature)):
                if change > MARGIN:
                    reward = REWARDS[2]
                self.accepted += abs(change) > MARGIN
                current, current_value = candidate, value
            for name in (destroy, repair):
                self.used[name] += 1
                scores[name][0] += reward
                scores[name][1] += 1
            if (index + 1) % settings.segment == 0:
                self._adapt(scores)
            if stop_when_complete and not best.left_out:
                break
        return best

    def cost(self, solution: Solution) -> float:
        return sum(tour.cost for tour in solution.tours.values())

    def _choose(self, operators: dict[str, Destroy] | dict[str, Repair]) -> str:
        names = list(operators)
        return self.rng.choices(names, [self.weights[name] for name in names])[0]

    def _adapt(self, scores: dict[str, list[float]]) -> None:
        """Move each weight towards the average reward the operator earned since the last time."""
        for name, (earned, uses) in scores.items():
            if uses:
                share = self.settings.reaction
                weight = self.weights[name] * (1 - share) + share * earned / uses
                self.weights[name] = max(LOWEST_WEIGHT, weight)
            scores[name] = [0.0, 0]

    def _without_smallest_tour(self, solution: Solution) -> Solution:
        smallest = min(solution.tours.values(), key=lambda t: (len(t.stops), t.cost, t.vehicle))
        tours = {key: tour for key, tour in solution.tours.items() if tour is not smallest}
        return Solution(tours, smallest.stops[1:-1])

    def _remove(self, solution: Solution, removed: list[int]) -> None:
        gone = set(removed)
        for vehicle, tour in list(solution.tours.items()):
            kept = [stop for stop in tour.stops if stop not in gone]
            if len(kept) == 2:
                del solution.tours[vehicle]
            elif len(kept) < len(tour.stops):
                shorter = Tour(self.network, vehicle, kept)
                if shorter.on_time:
                    solution.tours[vehicle] = shorter
                else:
                    # Only possible when a direct trip is slower than one through another stop.
                    del solution.tours[vehicle]
                    solution.left_out += kept[1:-1]
        solution.left_out += removed

    def pick(self, ranked: list[int], count: int, power: float) -> list[int]:
        """Take stops from a ranked list, mostly but not always from the front."""
        ranked = list(ranked)
        return [
            ranked.pop(int(len(ranked) * self.rng.random() ** power))
            for _ in range(min(count, len(ranked)))
        ]

    def insert(self, solution: Solution, fleet: int, regret: int) -> None:
        """Put back every stop that fits, one at a time.

        With a regret of 1, the cheapest insertion goes first. With k, it is the stop that would
        lose the most if it had to take its 2nd to k-th best vehicle instead of its best.
        """
        network = self.network
        waiting = sorted(solution.left_out)
        self.rng.shuffle(waiting)
        targets = dict(solution.tours)
        self._offer_empty(solution, targets, fleet)
        offers: dict[int, dict[int, tuple[float, int]]] = {stop: {} for stop in waiting}
        changed = list(targets)
        while waiting:
            for stop in waiting:
                offer = offers[stop]
                for vehicle in changed:
                    place = network.best_place(targets[vehicle], stop)
                    if place:
                        offer[vehicle] = place
                    else:
                        offer.pop(vehicle, None)
            chosen, chosen_rank = 0, (inf, inf)
            for stop in waiting:
                costs = sorted(place[0] for place in offers[stop].values())
                if not costs:
                    continue
                if regret == 1:
                    rank = (0.0, costs[0])
                else:
                    missing = (regret - len(costs)) * MISSING_CHOICE if len(costs) < regret else 0
                    rank = (
                        -(
                            sum(costs[1:regret])
                            - (min(len(costs), regret) - 1) * costs[0]
                            + missing
                        ),
                        costs[0],
                    )
                if rank < chosen_rank:
                    chosen, chosen_rank = stop, rank
            if not chosen:
                break
            vehicle = min(offers[chosen], key=lambda key: offers[chosen][key][0])
            tour = targets[vehicle]
            position = offers[chosen][vehicle][1]
            stops = [*tour.stops[:position], chosen, *tour.stops[position:]]
            solution.tours[vehicle] = targets[vehicle] = Tour(network, vehicle, stops)
            waiting.remove(chosen)
            changed = [vehicle]
            if len(tour.stops) == 2:
                before = set(targets)
                self._offer_empty(solution, targets, fleet)
                changed += [key for key in targets if key not in before]
                for key in before - targets.keys():
                    for offer in offers.values():
                        offer.pop(key, None)
        solution.left_out = waiting

    def _offer_empty(self, solution: Solution, targets: dict[int, Tour], fleet: int) -> None:
        """Offer the first unused vehicle of each kind while the fleet limit allows another."""
        for key in [key for key in targets if key not in solution.tours]:
            del targets[key]
        if len(solution.tours) >= fleet:
            return
        offered = set()
        for vehicle, kind in enumerate(self.kind):
            if vehicle not in solution.tours and kind not in offered:
                offered.add(kind)
                targets[vehicle] = Tour(self.network, vehicle, [0, 0])


# Ranks a stop with fewer choices than the regret looks at above every stop that has them all.
MISSING_CHOICE = 1e9


def random_removal(search: Search, solution: Solution, count: int) -> list[int]:
    served = [stop for tour in solution.tours.values() for stop in tour.stops[1:-1]]
    return search.rng.sample(served, min(count, len(served)))


def worst_removal(search: Search, solution: Solution, count: int) -> list[int]:
    """Prefer the stops whose removal shortens their tour the most."""
    leg = search.network.leg_cost
    saved = {}
    for tour in solution.tours.values():
        stops = tour.stops
        for before, stop, after in zip(stops, stops[1:], stops[2:], strict=False):
            saved[stop] = leg[before][stop] + leg[stop][after] - leg[before][after]
    ranked = sorted(saved, key=lambda stop: (-saved[stop], stop))
    return search.pick(ranked, count, power=3)


def related_removal(search: Search, solution: Solution, count: int) -> list[int]:
    """Prefer stops that are close to one random stop, both on the road and in time."""
    leave = {
        stop: departure
        for tour in solution.tours.values()
        for stop, departure in zip(tour.stops[1:-1], tour.departures[1:], strict=True)
    }
    if not leave:
        return []
    centre = search.rng.choice(sorted(leave))
    leg, scale = search.network.leg_cost, search.leg_scale or 1
    span = max(leave.values()) - min(leave.values()) or 1

    def difference(stop: int) -> tuple[float, int]:
        near = min(leg[centre][stop], leg[stop][centre]) / scale
        return (near + 0.5 * abs(leave[stop] - leave[centre]) / span, stop)

    return search.pick(sorted(leave, key=difference), count, power=4)


def greedy_insertion(search: Search, solution: Solution, fleet: int) -> None:
    search.insert(solution, fleet, regret=1)


def regret_insertion(search: Search, solution: Solution, fleet: int) -> None:
    search.insert(solution, fleet, regret=3)


DESTROY: dict[str, Destroy] = {
    "random_removal": random_removal,
    "worst_removal": worst_removal,
    "related_removal": related_removal,
}
REPAIR: dict[str, Repair] = {
    "greedy_insertion": greedy_insertion,
    "regret_insertion": regret_insertion,
}


def adaptive_search(
    problem: Problem,
    routes: list[Route],
    settings: SearchSettings,
    report: Callable[[float], None] = lambda _: None,
) -> StepResult:
    """Improve the routes, or return them unchanged if nothing better is found.

    `report` is called every round with the progress from 0 to 1. Rounds spent on using fewer
    vehicles report 0, because their number is not known in advance.
    """
    search = Search(problem, settings, report)
    network = search.network
    index_of = {vehicle.id: i for i, vehicle in enumerate(problem.scenario.vehicles)}
    tours = {}
    for route in routes:
        vehicle = index_of[route.vehicle_id]
        stops = [0, *(network.number[stop.order_id] for stop in route.stops), 0]
        tours[vehicle] = Tour(network, vehicle, stops)
    served = {stop for tour in tours.values() for stop in tour.stops}
    left_out = [stop for stop in network.number.values() if stop not in served]
    start = Solution(tours, left_out)
    best = search.run(start)
    if best is not start:
        routes = []
        for vehicle, tour in sorted(best.tours.items()):
            orders = [network.orders[stop - 1] for stop in tour.stops[1:-1]]
            built = problem.build(problem.scenario.vehicles[vehicle], orders)
            assert built is not None, "the search keeps every tour feasible"
            routes.append(built)
    operators = tuple(
        OperatorUse(name, search.used[name], search.weights[name]) for name in search.used
    )
    return StepResult(routes, MoveCounts(search.attempted, search.accepted), operators)
