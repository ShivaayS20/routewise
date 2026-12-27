"""The bundled street map, and the matching of scenario locations to its junctions."""

from dataclasses import dataclass
from datetime import datetime
from math import cos, hypot, radians
from pathlib import Path

from pydantic import TypeAdapter, ValidationError

from app.domain.models import CoordinateSystem, Location, Scenario
from app.routing.costs import PlanarCosts, TravelCosts
from app.routing.road_network import Road, RoadCosts, RoadNetwork

ROAD_MAP_PATH = Path(__file__).resolve().parents[2] / "data" / "road_maps" / "central_delhi.json"

# A location further than this from every junction is treated as wrong rather than guessed at.
MAX_SNAP_KILOMETRES = 0.2

_KILOMETRES_PER_DEGREE = 111.195

Point = tuple[float, float]


@dataclass(frozen=True, slots=True)
class MappedRoad:
    """A one-way street between two junctions. `speed` is in km/h.

    `line` is its shape as longitude and latitude, for display only.
    """

    origin: str
    destination: str
    kilometres: float
    speed: float
    kind: str
    name: str
    line: tuple[Point, ...]


@dataclass(frozen=True, slots=True)
class RoadMap:
    """Streets from OpenStreetMap. `nodes` maps junctions to longitude and latitude."""

    name: str
    attribution: str
    licence: str
    licence_url: str
    bounding_box: tuple[float, float, float, float]
    data_as_of: datetime
    extracted_at: datetime
    tool: str
    nodes: dict[str, Point]
    roads: tuple[MappedRoad, ...]

    def network(self) -> RoadNetwork:
        """Return the roads in kilometres and minutes. A road's `id` is its position in `roads`."""
        return RoadNetwork(
            Road(r.origin, r.destination, r.kilometres, 60 * r.kilometres / r.speed, id=index)
            for index, r in enumerate(self.roads)
        )

    def nearest_junction(self, location: Location) -> tuple[str, float]:
        """Return the closest junction and its straight-line distance in kilometres."""
        return min(
            (
                (node, kilometres_between(location, Location(*at)))
                for node, at in self.nodes.items()
            ),
            key=lambda found: (found[1], found[0]),
        )


class RoadMapError(ValueError):
    """The street map is damaged, or a scenario cannot be used with it."""


def kilometres_between(first: Location, second: Location) -> float:
    """Return the straight-line distance, treating the small area of a city as flat."""
    east = (second.x - first.x) * cos(radians((first.y + second.y) / 2))
    return hypot(east, second.y - first.y) * _KILOMETRES_PER_DEGREE


def load_road_map(path: Path = ROAD_MAP_PATH) -> RoadMap:
    try:
        road_map = TypeAdapter(RoadMap).validate_json(path.read_bytes(), extra="forbid")
    except ValidationError as error:
        raise RoadMapError(f"{path.name}: {error}") from error
    for road in road_map.roads:
        ends = [road_map.nodes.get(node) for node in (road.origin, road.destination)]
        if len(road.line) < 2 or [road.line[0], road.line[-1]] != ends:
            raise RoadMapError(
                f"{path.name}: road {road.origin} to {road.destination} does not join its junctions"
            )
        if road.speed <= 0:
            raise RoadMapError(
                f"{path.name}: road {road.origin} to {road.destination} has no speed"
            )
    return road_map


def snap_to_roads(scenario: Scenario, road_map: RoadMap) -> dict[str, str]:
    """Match the depot and orders to junctions, leaving out orders too far from any road."""
    places = {scenario.depot.id: scenario.depot.location}
    places |= {order.id: order.location for order in scenario.orders}
    node_by_place: dict[str, str] = {}
    for place_id, location in places.items():
        node, kilometres = road_map.nearest_junction(location)
        if kilometres <= MAX_SNAP_KILOMETRES:
            node_by_place[place_id] = node
    if scenario.depot.id not in node_by_place:
        raise RoadMapError(
            f"scenario {scenario.id}: the depot is more than {MAX_SNAP_KILOMETRES * 1000:.0f} m "
            f"from every road in {road_map.name}"
        )
    return node_by_place


def prepare_costs(scenario: Scenario, road_map: RoadMap) -> TravelCosts:
    """Use roads for real places, and straight lines only for abstract planar scenarios."""
    if scenario.coordinate_system is CoordinateSystem.PLANAR:
        return PlanarCosts(scenario)
    return RoadCosts(road_map.network(), snap_to_roads(scenario, road_map))
