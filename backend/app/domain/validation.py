from collections import Counter
from collections.abc import Iterator
from math import isfinite

from app.domain.models import CoordinateSystem, Location, Order, Scenario, Vehicle


def scenario_problems(scenario: Scenario) -> list[str]:
    """Return every reason the input is malformed.

    Well-formed orders that no vehicle can serve are planning outcomes, not input errors.
    """
    problems = [
        f"{label} must not be empty"
        for label, items in (("vehicles", scenario.vehicles), ("orders", scenario.orders))
        if not items
    ]
    ids = [scenario.id, scenario.depot.id]
    ids += [vehicle.id for vehicle in scenario.vehicles]
    ids += [order.id for order in scenario.orders]
    if not all(id_.strip() for id_ in ids):
        problems.append("ids must not be blank")
    problems += _duplicates("vehicle", [vehicle.id for vehicle in scenario.vehicles])
    problems += _duplicates(
        "location", [scenario.depot.id, *(order.id for order in scenario.orders)]
    )
    problems += _location_problems("depot", scenario.depot.location, scenario.coordinate_system)
    for vehicle in scenario.vehicles:
        problems += _vehicle_problems(vehicle)
    for order in scenario.orders:
        problems += _order_problems(order)
        problems += _location_problems(
            f"order {order.id}", order.location, scenario.coordinate_system
        )
    return problems


def _duplicates(kind: str, ids: list[str]) -> list[str]:
    return [f"duplicate {kind} id: {id_}" for id_, count in Counter(ids).items() if count > 1]


def _vehicle_problems(vehicle: Vehicle) -> Iterator[str]:
    label = f"vehicle {vehicle.id}"
    if not all(map(isfinite, (vehicle.capacity, vehicle.shift_start, vehicle.shift_end))):
        yield f"{label}: values must be finite"
        return
    if vehicle.capacity <= 0:
        yield f"{label}: capacity must be positive"
    if vehicle.shift_start < 0:
        yield f"{label}: shift must not start before the scenario"
    if vehicle.shift_end <= vehicle.shift_start:
        yield f"{label}: shift must end after it starts"


def _order_problems(order: Order) -> Iterator[str]:
    label = f"order {order.id}"
    values = (order.demand, order.window_start, order.window_end, order.service_duration)
    if not all(map(isfinite, values)):
        yield f"{label}: values must be finite"
        return
    if order.demand <= 0:
        yield f"{label}: demand must be positive"
    if order.service_duration < 0:
        yield f"{label}: service duration must not be negative"
    if order.window_start < 0:
        yield f"{label}: time window must not open before the scenario starts"
    if order.window_end < order.window_start:
        yield f"{label}: time window must not close before it opens"


def _location_problems(label: str, location: Location, system: CoordinateSystem) -> Iterator[str]:
    if not (isfinite(location.x) and isfinite(location.y)):
        yield f"{label}: coordinates must be finite"
    elif system is CoordinateSystem.GEOGRAPHIC and not (
        -180 <= location.x <= 180 and -90 <= location.y <= 90
    ):
        yield f"{label}: longitude or latitude is out of range"
