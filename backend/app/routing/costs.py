from dataclasses import dataclass
from math import dist
from typing import Protocol

from app.domain.models import CoordinateSystem, Scenario


@dataclass(frozen=True, slots=True)
class Travel:
    distance: float
    duration: float


class TravelCosts(Protocol):
    def between(self, origin_id: str, destination_id: str) -> Travel | None:
        """Return directed travel between depot or order IDs, or None if no path exists."""


class PlanarCosts:
    """Straight-line travel at one distance unit per time unit, as Solomon instances define it."""

    def __init__(self, scenario: Scenario) -> None:
        if scenario.coordinate_system is not CoordinateSystem.PLANAR:
            raise ValueError(f"scenario {scenario.id} does not use planar coordinates")
        depot = scenario.depot
        self._points = {depot.id: (depot.location.x, depot.location.y)}
        for order in scenario.orders:
            self._points[order.id] = (order.location.x, order.location.y)

    def between(self, origin_id: str, destination_id: str) -> Travel:
        length = dist(self._points[origin_id], self._points[destination_id])
        return Travel(distance=length, duration=length)
