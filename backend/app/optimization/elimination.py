from collections.abc import Iterable

from app.domain.models import ObjectiveMode, Route
from app.domain.plan_validation import TOLERANCE, validate_plan
from app.optimization.evaluation import MoveCounts, Problem, StepResult, assemble_plan
from app.optimization.insertion import best_insertion, most_constrained_first


def eliminate_vehicles(problem: Problem, routes: list[Route]) -> StepResult:
    """Empty whole routes into the others.

    When the goal is to use fewer vehicles this may add distance. Otherwise it must lower the cost.
    """
    return reduce_routes(
        problem, routes, at_any_cost=problem.mode is ObjectiveMode.VEHICLES_THEN_DISTANCE
    )


def reduce_routes(
    problem: Problem, routes: list[Route], *, at_any_cost: bool, target: int = 0
) -> StepResult:
    """Remove one route at a time until none can go or only `target` are left.

    Routes with the fewest orders are tried first, then the shortest, then by vehicle ID. The
    search starts again after every success, because the remaining routes have changed.
    """
    current = {route.vehicle_id: route for route in routes}
    attempted = accepted = 0
    eliminated = True
    while eliminated and len(current) > target:
        eliminated = False
        for candidate in sorted(
            current.values(), key=lambda r: (len(r.stops), r.distance, r.vehicle_id)
        ):
            attempted += 1
            remaining = _reinsert_orders(problem, current, candidate)
            if remaining is None:
                continue
            saves = _total_cost(problem, remaining.values()) < (
                _total_cost(problem, current.values()) - TOLERANCE
            )
            if (at_any_cost or saves) and _is_valid(problem, remaining.values()):
                current = remaining
                accepted += 1
                eliminated = True
                break
    return StepResult(list(current.values()), MoveCounts(attempted, accepted))


def _reinsert_orders(
    problem: Problem, routes: dict[str, Route], candidate: Route
) -> dict[str, Route] | None:
    """Return new routes without the candidate, or None if any of its orders has no place."""
    remaining = {key: route for key, route in routes.items() if route is not candidate}
    for order in sorted(problem.orders_on(candidate), key=most_constrained_first):
        route = best_insertion(problem, remaining, order, may_open_vehicle=False)
        if route is None:
            return None
        remaining[route.vehicle_id] = route
    return remaining


def _total_cost(problem: Problem, routes: Iterable[Route]) -> float:
    return sum(problem.cost(route) for route in routes)


def _is_valid(problem: Problem, routes: Iterable[Route]) -> bool:
    plan = assemble_plan(problem.scenario, "elimination", problem.mode, routes, problem.costs)
    return not validate_plan(problem.scenario, plan, problem.costs)
