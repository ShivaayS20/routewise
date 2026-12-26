"""Canonical planning models.

Times are decimal minutes from the scenario start. Distances use the scenario's own unit:
kilometres for geographic scenarios, coordinate units for planar ones.
"""

from dataclasses import dataclass
from datetime import time
from enum import StrEnum


class CoordinateSystem(StrEnum):
    PLANAR = "planar"
    GEOGRAPHIC = "geographic"


class ObjectiveMode(StrEnum):
    VEHICLES_THEN_DISTANCE = "vehicles_then_distance"
    OPERATIONAL_DISTANCE = "operational_distance"
    OPERATIONAL_DURATION = "operational_duration"


class PlanStatus(StrEnum):
    OPTIMAL = "optimal"
    FEASIBLE = "feasible"
    BEST_KNOWN = "best_known"
    TIME_LIMIT_REACHED = "time_limit_reached"
    NO_FEASIBLE_SOLUTION = "no_feasible_solution"


class UnservedReason(StrEnum):
    CAPACITY = "capacity"
    TIME_WINDOW = "time_window"
    SHIFT = "shift"
    UNREACHABLE = "unreachable"
    INVALID_COORDINATE = "invalid_coordinate"
    NO_FEASIBLE_INSERTION = "no_feasible_insertion"


@dataclass(frozen=True, slots=True)
class Location:
    """`x` is longitude and `y` is latitude in geographic scenarios."""

    x: float
    y: float


@dataclass(frozen=True, slots=True)
class Depot:
    id: str
    location: Location


@dataclass(frozen=True, slots=True)
class Order:
    """The window bounds service start, not arrival."""

    id: str
    location: Location
    demand: float
    window_start: float
    window_end: float
    service_duration: float


@dataclass(frozen=True, slots=True)
class Vehicle:
    id: str
    capacity: float
    shift_start: float
    shift_end: float


@dataclass(frozen=True, slots=True)
class Scenario:
    id: str
    name: str
    description: str
    is_demonstration_data: bool
    coordinate_system: CoordinateSystem
    starts_at: time | None
    depot: Depot
    vehicles: tuple[Vehicle, ...]
    orders: tuple[Order, ...]


@dataclass(frozen=True, slots=True)
class Stop:
    order_id: str
    arrival: float
    service_start: float
    departure: float
    cumulative_load: float


@dataclass(frozen=True, slots=True)
class Route:
    """Starts and ends at the scenario depot, which is not listed as a stop."""

    vehicle_id: str
    depot_departure: float
    stops: tuple[Stop, ...]
    depot_return: float
    distance: float


@dataclass(frozen=True, slots=True)
class UnservedOrder:
    order_id: str
    reason: UnservedReason


@dataclass(frozen=True, slots=True)
class Plan:
    scenario_id: str
    algorithm: str
    objective_mode: ObjectiveMode
    status: PlanStatus
    routes: tuple[Route, ...]
    unserved: tuple[UnservedOrder, ...]
