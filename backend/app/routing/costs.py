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

    def is_located(self, place_id: str) -> bool:
        """Say whether travel can be measured from this depot or order at all."""


class PlanarCosts:
    """Straight-line travel at one distance unit per time unit, as Solomon instances define it."""

    def __init__(self, scenario: Scenario) -> None:
        if scenario.coordinate_system is not CoordinateSystem.PLANAR:
            raise ValueError(f"scenario {scenario.id} does not use planar coordinates")
        depot = scenario.depot
        points = {depot.id: (depot.location.x, depot.location.y)}
        for order in scenario.orders:
            points[order.id] = (order.location.x, order.location.y)
        self._travel: dict[tuple[str, str], Travel] = {}
        for origin_id, origin in points.items():
            for destination_id, destination in points.items():
                length = dist(origin, destination)
                self._travel[origin_id, destination_id] = Travel(length, length)

    def between(self, origin_id: str, destination_id: str) -> Travel:
        return self._travel[origin_id, destination_id]

    def is_located(self, place_id: str) -> bool:
        return (place_id, place_id) in self._travel
