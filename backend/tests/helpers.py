from collections.abc import Iterable
from dataclasses import replace
from random import Random
from time import monotonic, sleep
from typing import Any

from fastapi.testclient import TestClient

from app.domain.models import (
    CoordinateSystem,
    Depot,
    Location,
    ObjectiveMode,
    Order,
    Route,
    Scenario,
    Vehicle,
)
from app.optimization.evaluation import Problem
from app.routing.costs import PlanarCosts, Travel


class BlockedCosts:
    """Planar costs with no path along the given directed legs."""

    def __init__(self, scenario: Scenario, *blocked: tuple[str, str]) -> None:
        self._open_costs = PlanarCosts(scenario)
        self._blocked = blocked

    def between(self, origin_id: str, destination_id: str) -> Travel | None:
        if (origin_id, destination_id) in self._blocked:
            return None
        return self._open_costs.between(origin_id, destination_id)

    def is_located(self, place_id: str) -> bool:
        return self._open_costs.is_located(place_id)


def with_order(scenario: Scenario, order_id: str, **changes: Any) -> Scenario:
    return replace(
        scenario,
        orders=tuple(
            replace(order, **changes) if order.id == order_id else order
            for order in scenario.orders
        ),
    )


def with_vehicles(scenario: Scenario, **changes: Any) -> Scenario:
    return replace(
        scenario, vehicles=tuple(replace(vehicle, **changes) for vehicle in scenario.vehicles)
    )


def random_scenario(seed: int) -> Scenario:
    """Small scenarios with mixed fleets, tight windows and some unservable orders."""
    rng = Random(seed)

    def random_order(index: int) -> Order:
        opens = rng.uniform(0, 150)
        return Order(
            id=f"O{index}",
            location=Location(rng.uniform(-50, 50), rng.uniform(-50, 50)),
            demand=rng.uniform(1, 25),
            window_start=opens,
            window_end=opens + rng.uniform(0, 80),
            service_duration=rng.uniform(0, 10),
        )

    def vehicle(index: int) -> Vehicle:
        starts = rng.uniform(0, 40)
        return Vehicle(f"V{index}", rng.uniform(15, 60), starts, starts + rng.uniform(80, 220))

    return Scenario(
        id=f"random-{seed}",
        name="Random",
        description="",
        is_demonstration_data=True,
        coordinate_system=CoordinateSystem.PLANAR,
        starts_at=None,
        depot=Depot("depot", Location(0, 0)),
        vehicles=tuple(vehicle(index) for index in range(rng.randint(1, 5))),
        orders=tuple(random_order(index) for index in range(rng.randint(1, 25))),
    )


def sequences(routes: Iterable[Route]) -> dict[str, str]:
    """Map each vehicle to its order IDs joined into one string."""
    return {route.vehicle_id: "".join(stop.order_id for stop in route.stops) for route in routes}


def order(
    order_id: str,
    x: float,
    y: float,
    demand: float = 1,
    window: tuple[float, float] = (0, 100),
) -> Order:
    return Order(order_id, Location(x, y), demand, *window, service_duration=0)


def problem_with_routes(
    mode: ObjectiveMode, *routes: list[Order], vehicles: tuple[Vehicle, ...] = ()
) -> tuple[Problem, list[Route]]:
    """Build one route per vehicle. Vehicles default to capacity 10 and a shift of 0 to 100."""
    vehicles = vehicles or tuple(Vehicle(f"V{i + 1}", 10, 0, 100) for i in range(len(routes)))
    orders = tuple(order for route in routes for order in route)
    scenario = replace(random_scenario(0), vehicles=vehicles, orders=orders)
    problem = Problem(scenario, PlanarCosts(scenario), mode)
    built = [problem.build(v, r) for v, r in zip(vehicles, routes, strict=False)]
    assert all(built)
    return problem, [route for route in built if route]


def run_plan(client: TestClient, **request: object) -> Any:
    """Start a plan through the API and return the run once it has ended."""
    response = client.post("/api/plans", json=request)
    assert response.status_code == 202, response.text
    job = response.json()
    limit = monotonic() + 60
    while job["status"] in ("queued", "running"):
        assert monotonic() < limit, "planning took too long"
        sleep(0.005)
        job = client.get(f"/api/plans/{job['id']}").json()
    return job
