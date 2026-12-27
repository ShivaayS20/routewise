"""Google OR-Tools as an outside reference for the Solomon objective.

OR-Tools works in whole numbers, so inputs are scaled for it alone. Its routes are rebuilt and
validated from the original values, and only those results are reported.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from importlib.metadata import version
from math import ceil, floor
from time import perf_counter

from ortools.constraint_solver import pywrapcp, routing_enums_pb2

from app.domain.models import ObjectiveMode, Plan, Route, Scenario
from app.domain.objective import Objective, measure
from app.domain.plan_validation import validate_plan
from app.optimization.evaluation import Problem, assemble_plan
from app.routing.costs import Travel, TravelCosts

SCALE = 10_000
ROUNDING = (
    "Distances to nearest. Travel, service times, window openings and demands up; window closings "
    "and capacities down, so that rounding never allows a late or overloaded route."
)
FIRST_SOLUTION = "PARALLEL_CHEAPEST_INSERTION"
METAHEURISTIC = "GUIDED_LOCAL_SEARCH"

_MODE = ObjectiveMode.VEHICLES_THEN_DISTANCE
_LARGEST_INTEGER = 2**63 - 1
# Products such as 0.07 * 10_000 can land just above the whole number they stand for.
_FLOAT_NOISE = 1e-6


@dataclass(frozen=True, slots=True)
class IntegerModel:
    """The scaled problem. Node 0 is the depot, and orders follow in scenario order.

    `times[a][b]` is the service time at `a` plus the travel time to `b`.
    """

    distances: list[list[int]]
    times: list[list[int]]
    windows: list[tuple[int, int]]
    demands: list[int]
    capacities: list[int]
    shifts: list[tuple[int, int]]
    vehicle_cost: int


@dataclass(frozen=True, slots=True)
class ReferenceRun:
    """A plan validated at full precision, or one serving nothing if no solution was found."""

    plan: Plan
    objective: Objective
    solver_status: str
    vehicle_cost: int
    runtime_seconds: float


def solver_version() -> str:
    return version("ortools")


def scale_up(value: float) -> int:
    return ceil(value * SCALE - _FLOAT_NOISE)


def scale_down(value: float) -> int:
    return floor(value * SCALE + _FLOAT_NOISE)


def scale_nearest(value: float) -> int:
    return round(value * SCALE)


def build_integer_model(scenario: Scenario, costs: TravelCosts) -> IntegerModel:
    places = [scenario.depot.id, *(order.id for order in scenario.orders)]
    service = [0.0, *(order.service_duration for order in scenario.orders)]
    travel = [[_travel(costs, a, b) for b in places] for a in places]
    distances = [[scale_nearest(leg.distance) for leg in row] for row in travel]
    model = IntegerModel(
        distances=distances,
        times=[
            [scale_up(service[index]) + scale_up(leg.duration) for leg in row]
            for index, row in enumerate(travel)
        ],
        windows=[(scale_up(o.window_start), scale_down(o.window_end)) for o in scenario.orders],
        demands=[0, *(scale_up(order.demand) for order in scenario.orders)],
        capacities=[scale_down(vehicle.capacity) for vehicle in scenario.vehicles],
        shifts=[(scale_up(v.shift_start), scale_down(v.shift_end)) for v in scenario.vehicles],
        vehicle_cost=vehicle_cost(distances, len(scenario.vehicles)),
    )
    _check_integer_range(model)
    return model


def _travel(costs: TravelCosts, origin_id: str, destination_id: str) -> Travel:
    travel = costs.between(origin_id, destination_id)
    if travel is None:
        raise ValueError(f"no path from {origin_id} to {destination_id}")
    return travel


def vehicle_cost(distances: Sequence[Sequence[int]], vehicle_count: int) -> int:
    """Return a cost per used vehicle that outweighs any possible difference in distance.

    Every order is left once and every used vehicle leaves the depot once. A plan therefore has at
    most orders + vehicles legs, none longer than the longest one.
    """
    order_count = len(distances) - 1
    longest = max(map(max, distances))
    return (order_count + vehicle_count) * longest + 1


def _check_integer_range(model: IntegerModel) -> None:
    vehicles = len(model.capacities)
    # One more vehicle cost covers the distance, which is below it by construction.
    largest_objective = (vehicles + 1) * model.vehicle_cost
    longest_schedule = max(end for _, end in model.shifts) + max(map(max, model.times))
    if max(largest_objective, longest_schedule, sum(model.demands)) > _LARGEST_INTEGER:
        raise OverflowError("the scaled problem does not fit in 64-bit integers")


def solve_with_or_tools(
    scenario: Scenario, costs: TravelCosts, time_limit_seconds: int
) -> ReferenceRun:
    """Search until the time limit, minimising vehicles first and distance second."""
    started = perf_counter()
    model = build_integer_model(scenario, costs)
    status, visits = _search(model, time_limit_seconds)

    problem = Problem(scenario, costs, _MODE)
    routes: list[Route] = []
    for vehicle, nodes in zip(scenario.vehicles, visits, strict=True):
        if not nodes:
            continue
        route = problem.build(vehicle, [scenario.orders[node - 1] for node in nodes])
        if route is None:
            raise RuntimeError(f"OR-Tools route for {vehicle.id} is infeasible at full precision")
        routes.append(route)
    plan = assemble_plan(scenario, "or_tools", _MODE, routes, costs)
    if violations := validate_plan(scenario, plan, costs):
        raise RuntimeError("; ".join(violation.message for violation in violations))
    runtime = perf_counter() - started
    return ReferenceRun(plan, measure(plan), status, model.vehicle_cost, runtime)


def _search(model: IntegerModel, time_limit_seconds: int) -> tuple[str, list[list[int]]]:
    """Return the solver's status and the nodes each vehicle visits, all empty if it failed."""
    vehicle_count = len(model.capacities)
    manager = pywrapcp.RoutingIndexManager(len(model.distances), vehicle_count, 0)
    routing = pywrapcp.RoutingModel(manager)

    routing.SetArcCostEvaluatorOfAllVehicles(routing.RegisterTransitMatrix(model.distances))
    routing.SetFixedCostOfAllVehicles(model.vehicle_cost)
    routing.AddDimensionWithVehicleCapacity(
        routing.RegisterUnaryTransitVector(model.demands), 0, model.capacities, True, "load"
    )
    latest = max(end for _, end in model.shifts)
    # Vehicles may wait for as long as they need, and need not leave at time 0.
    routing.AddDimension(routing.RegisterTransitMatrix(model.times), latest, latest, False, "time")
    time = routing.GetDimensionOrDie("time")
    for node, (opens, closes) in enumerate(model.windows, start=1):
        time.CumulVar(manager.NodeToIndex(node)).SetRange(opens, closes)
    for vehicle, (start, end) in enumerate(model.shifts):
        time.CumulVar(routing.Start(vehicle)).SetRange(start, end)
        time.CumulVar(routing.End(vehicle)).SetRange(start, end)

    parameters = pywrapcp.DefaultRoutingSearchParameters()
    parameters.first_solution_strategy = routing_enums_pb2.FirstSolutionStrategy.Value.Value(
        FIRST_SOLUTION
    )
    parameters.local_search_metaheuristic = routing_enums_pb2.LocalSearchMetaheuristic.Value.Value(
        METAHEURISTIC
    )
    parameters.time_limit.FromSeconds(time_limit_seconds)
    solution = routing.SolveWithParameters(parameters)
    status = routing_enums_pb2.RoutingSearchStatus.Value.Name(routing.status())

    visits: list[list[int]] = [[] for _ in range(vehicle_count)]
    if solution:
        for vehicle, nodes in enumerate(visits):
            index = solution.Value(routing.NextVar(routing.Start(vehicle)))
            while not routing.IsEnd(index):
                nodes.append(manager.IndexToNode(index))
                index = solution.Value(routing.NextVar(index))
    return status, visits
