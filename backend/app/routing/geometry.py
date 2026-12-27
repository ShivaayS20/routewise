"""Shapes for drawing the street map and planned routes. Nothing here affects planning."""

from dataclasses import dataclass
from datetime import datetime
from itertools import pairwise

from app.domain.models import Plan, Route, Scenario
from app.routing.road_map import Point, RoadMap
from app.routing.road_network import RoadCosts

TOLERANCE = 1e-6


@dataclass(frozen=True, slots=True)
class RoutePath:
    """The streets a vehicle drives, as longitude and latitude.

    There is one leg to each stop in order, then one back to the depot. A leg between two places at
    the same junction is that single point.
    """

    vehicle_id: str
    legs: tuple[tuple[Point, ...], ...]


@dataclass(frozen=True, slots=True)
class Street:
    kind: str
    line: tuple[Point, ...]


@dataclass(frozen=True, slots=True)
class StreetMap:
    attribution: str
    licence_url: str
    data_as_of: datetime
    bounding_box: tuple[float, float, float, float]
    streets: tuple[Street, ...]


class RoutePathError(RuntimeError):
    """A traced route does not match its plan, which is always a defect."""


def street_map(road_map: RoadMap) -> StreetMap:
    """Return each street once, although a two-way street is two roads."""
    lines = {min(road.line, road.line[::-1]): road.kind for road in road_map.roads}
    return StreetMap(
        road_map.attribution,
        road_map.licence_url,
        road_map.data_as_of,
        road_map.bounding_box,
        tuple(Street(kind, line) for line, kind in lines.items()),
    )


def trace_routes(
    scenario: Scenario, plan: Plan, costs: RoadCosts, road_map: RoadMap
) -> tuple[RoutePath, ...]:
    return tuple(_trace_route(scenario.depot.id, route, costs, road_map) for route in plan.routes)


def _trace_route(depot_id: str, route: Route, costs: RoadCosts, road_map: RoadMap) -> RoutePath:
    places = [depot_id, *(stop.order_id for stop in route.stops), depot_id]
    legs = []
    kilometres = 0.0
    for origin, destination in pairwise(places):
        start = road_map.nodes[costs.node_of(origin)]
        points = [start]
        for road in costs.roads_between(origin, destination):
            mapped = road_map.roads[road.id]
            if mapped.line[0] != points[-1]:
                raise RoutePathError(f"route {route.vehicle_id}: the roads to {destination} break")
            points.extend(mapped.line[1:])
            kilometres += mapped.kilometres
        if points[-1] != road_map.nodes[costs.node_of(destination)]:
            raise RoutePathError(f"route {route.vehicle_id}: the roads do not reach {destination}")
        legs.append(tuple(points))
    if abs(kilometres - route.distance) > TOLERANCE:
        raise RoutePathError(
            f"route {route.vehicle_id}: its roads are {kilometres} km long, "
            f"but the plan says {route.distance} km"
        )
    return RoutePath(route.vehicle_id, tuple(legs))
