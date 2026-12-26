from itertools import combinations

from app.domain.models import Route
from app.domain.plan_validation import TOLERANCE
from app.optimization.evaluation import MoveCounts, Problem, StepResult


def two_opt(problem: Problem, routes: list[Route]) -> StepResult:
    """Reverse the segment that lowers each route's cost most, until no reversal helps.

    Stops stay on their vehicle, so the served orders and vehicle count cannot change and comparing
    route costs is the same as comparing whole objectives.
    """
    attempted = accepted = 0
    improved: list[Route] = []
    for route in routes:
        best = route
        while True:
            candidates = _reversals(problem, best)
            attempted += len(candidates)
            feasible = [candidate for candidate in candidates if candidate]
            challenger = min(feasible, key=problem.cost, default=best)
            # The margin stops rounding noise from accepting moves for ever.
            if problem.cost(challenger) >= problem.cost(best) - TOLERANCE:
                break
            best = challenger
            accepted += 1
        improved.append(best)
    return StepResult(improved, MoveCounts(attempted, accepted))


def _reversals(problem: Problem, route: Route) -> list[Route | None]:
    """Build the route for every reversed segment, with None for infeasible ones."""
    orders = problem.orders_on(route)
    vehicle = problem.vehicle_of(route)
    return [
        problem.build(vehicle, [*orders[:start], *reversed(orders[start:end]), *orders[end:]])
        for start, end in combinations(range(len(orders) + 1), 2)
        if end - start > 1
    ]
