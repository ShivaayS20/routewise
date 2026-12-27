from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from heapq import heappop, heappush
from math import isfinite

from app.routing.costs import Travel


@dataclass(frozen=True, slots=True)
class Road:
    """A one-way connection. A two-way street is two roads.

    `id` tells apart roads that join the same two nodes.
    """

    origin: str
    destination: str
    distance: float
    duration: float
    id: int = 0


@dataclass(frozen=True, slots=True)
class FastestPaths:
    """Paths from one node. `arrived_by` holds the last road of the path to each node on the way."""

    travel: dict[str, Travel]
    arrived_by: dict[str, Road]

    def roads_to(self, destination: str) -> tuple[Road, ...]:
        """Return the roads to a node in `travel`, in driving order."""
        roads: list[Road] = []
        while road := self.arrived_by.get(roads[-1].origin if roads else destination):
            roads.append(road)
        return tuple(reversed(roads))


class RoadNetwork:
    def __init__(self, roads: Iterable[Road]) -> None:
        self._exits: dict[str, list[Road]] = {}
        for road in roads:
            # Dijkstra's algorithm is only correct for non-negative costs.
            if not all(isfinite(cost) and cost >= 0 for cost in (road.distance, road.duration)):
                raise ValueError(
                    f"road {road.origin} to {road.destination}: "
                    "distance and duration must be finite and not negative"
                )
            self._exits.setdefault(road.origin, []).append(road)
            self._exits.setdefault(road.destination, [])

    def __contains__(self, node: str) -> bool:
        return node in self._exits

    def fastest_paths(self, origin: str, destinations: Iterable[str]) -> FastestPaths:
        """Run Dijkstra's algorithm from one node, leaving out unreachable destinations.

        Paths minimise duration, then distance. The search stops once every destination is settled.
        """
        pending = set(destinations)
        travel: dict[str, Travel] = {}
        arrived_by: dict[str, Road] = {}
        best = {origin: (0.0, 0.0)}
        settled: set[str] = set()
        queue = [(0.0, 0.0, origin)]
        while queue and pending:
            duration, distance, node = heappop(queue)
            if node in settled:
                continue
            settled.add(node)
            if node in pending:
                pending.remove(node)
                travel[node] = Travel(distance, duration)
            for road in self._exits[node]:
                cost = (duration + road.duration, distance + road.distance)
                known = best.get(road.destination)
                if known is None or cost < known:
                    best[road.destination] = cost
                    arrived_by[road.destination] = road
                    heappush(queue, (*cost, road.destination))
        return FastestPaths(travel, arrived_by)


class RoadCosts:
    """Travel between a scenario's places, computed once for only the nodes they use.

    Places missing from `node_by_place` have no known location, so nothing reaches them.
    """

    def __init__(self, network: RoadNetwork, node_by_place: Mapping[str, str]) -> None:
        for place, node in node_by_place.items():
            if node not in network:
                raise ValueError(f"{place} is placed at {node}, which is not in the road network")
        nodes = set(node_by_place.values())
        self._node_by_place = dict(node_by_place)
        self._paths = {node: network.fastest_paths(node, nodes) for node in nodes}

    def between(self, origin_id: str, destination_id: str) -> Travel | None:
        origin = self._node_by_place.get(origin_id)
        destination = self._node_by_place.get(destination_id)
        if origin is None or destination is None:
            return None
        return self._paths[origin].travel.get(destination)

    def node_of(self, place_id: str) -> str:
        return self._node_by_place[place_id]

    def roads_between(self, origin_id: str, destination_id: str) -> tuple[Road, ...]:
        """Return the roads behind `between`, for a pair that has a path."""
        paths = self._paths[self._node_by_place[origin_id]]
        return paths.roads_to(self._node_by_place[destination_id])

    def is_located(self, place_id: str) -> bool:
        return place_id in self._node_by_place
