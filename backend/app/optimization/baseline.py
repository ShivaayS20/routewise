from app.domain.models import Order, Route, Vehicle
from app.optimization.evaluation import Problem, StepResult


def nearest_feasible(problem: Problem) -> StepResult:
    """Fill vehicles in listed order, always driving to the nearest order that still fits.

    Equal distances are settled by order ID. The planning goal is ignored.
    """
    remaining = {order.id: order for order in problem.scenario.orders}
    routes: list[Route] = []
    for vehicle in problem.scenario.vehicles:
        visited: list[Order] = []
        route: Route | None = None
        while extension := _nearest_extension(problem, vehicle, visited, remaining):
            order, route = extension
            visited.append(order)
            del remaining[order.id]
        if route:
            routes.append(route)
    return StepResult(routes)


def _nearest_extension(
    problem: Problem, vehicle: Vehicle, visited: list[Order], remaining: dict[str, Order]
) -> tuple[Order, Route] | None:
    position = visited[-1].id if visited else problem.scenario.depot.id
    reachable = [
        (travel.distance, order_id)
        for order_id in remaining
        if (travel := problem.costs.between(position, order_id))
    ]
    for _, order_id in sorted(reachable):
        order = remaining[order_id]
        if route := problem.build(vehicle, [*visited, order]):
            return order, route
    return None
