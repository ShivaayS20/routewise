"""Download the demonstration area's streets from OpenStreetMap and save them for offline use.

The saved file is bundled, so this is only needed to refresh it. Usage, from `backend`, after
installing the `maps` extra: python -m app.routing.osm_import
"""

import json
from collections.abc import Iterable, Mapping
from datetime import UTC, datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any

from app.routing.road_map import ROAD_MAP_PATH

# West, south, east, north: about 5 km around Connaught Place.
BOUNDING_BOX = (77.194, 28.610, 77.244, 28.654)

# Assumed average speeds in km/h, including stops at junctions. They are not measurements.
SPEEDS = {
    "motorway": 50,
    "trunk": 40,
    "primary": 35,
    "secondary": 30,
    "tertiary": 25,
    "unclassified": 20,
    "residential": 20,
    "living_street": 10,
}


def road_kind(tags: Mapping[str, Any]) -> str | None:
    """Return the slowest known kind of a merged street, or None if delivery vans may not use it."""
    if "no" in _values(tags.get("access")):
        return None
    kinds = [str(value).removesuffix("_link") for value in _values(tags.get("highway"))]
    if not kinds or any(kind not in SPEEDS for kind in kinds):
        return None
    return min(kinds, key=lambda kind: SPEEDS[kind])


def road_speed(kind: str, tags: Mapping[str, Any]) -> float:
    """Return the assumed speed, or the signposted limit where that is lower."""
    limits = [float(value) for value in _values(tags.get("maxspeed")) if str(value).isdigit()]
    return min([SPEEDS[kind], *(limit for limit in limits if limit > 0)])


def _values(tag: object) -> list[Any]:
    """OSMnx gives a list when it merges streets whose tags differ."""
    if tag is None:
        return []
    return tag if isinstance(tag, list) else [tag]


def write_road_map(
    path: Path,
    details: Mapping[str, Any],
    nodes: Mapping[str, tuple[float, float]],
    roads: Iterable[Mapping[str, Any]],
) -> None:
    """Write JSON with one node or road per line, which keeps later changes readable."""

    def lines(items: Iterable[str]) -> str:
        return ",\n".join(items)

    def compact(value: object) -> str:
        return json.dumps(value, ensure_ascii=False, separators=(",", ":"))

    head = lines(f"{compact(key)}: {compact(value)}" for key, value in details.items())
    node_lines = lines(f"{compact(key)}:{compact(value)}" for key, value in nodes.items())
    road_lines = lines(map(compact, roads))
    text = f'{{\n{head},\n"nodes": {{\n{node_lines}\n}},\n"roads": [\n{road_lines}\n]\n}}\n'
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8", newline="\n")


def main() -> None:
    import networkx
    import osmnx

    with TemporaryDirectory() as cache:
        osmnx.settings.cache_folder = cache
        graph = osmnx.graph_from_bbox(BOUNDING_BOX, network_type="drive")
        [response] = Path(cache).glob("*.json")
        data_as_of = json.loads(response.read_bytes())["osm3s"]["timestamp_osm_base"]

    closed = [
        (origin, destination, key)
        for origin, destination, key, tags in graph.edges(keys=True, data=True)
        if road_kind(tags) is None or origin == destination
    ]
    graph.remove_edges_from(closed)
    # Keep the largest area in which every place can be reached from every other.
    connected = max(networkx.strongly_connected_components(graph), key=len)

    nodes = {
        str(node): (round(tags["x"], 6), round(tags["y"], 6))
        for node, tags in sorted(graph.nodes(data=True))
        if node in connected
    }
    roads = []
    for origin, destination, _, tags in sorted(graph.edges(keys=True, data=True), key=_edge_order):
        if origin not in connected or destination not in connected:
            continue
        kind = road_kind(tags)
        assert kind is not None, "closed roads were removed"
        ends = [nodes[str(origin)], nodes[str(destination)]]
        line = tags["geometry"].coords if "geometry" in tags else ends
        roads.append(
            {
                "origin": str(origin),
                "destination": str(destination),
                "kilometres": round(float(tags["length"]) / 1000, 5),
                "speed": road_speed(kind, tags),
                "kind": kind,
                "name": " / ".join(map(str, _values(tags.get("name")))),
                "line": [(round(x, 6), round(y, 6)) for x, y in line],
            }
        )
    details = {
        "name": "Central Delhi around Connaught Place",
        "attribution": "© OpenStreetMap contributors",
        "licence": "Open Database License (ODbL) 1.0",
        "licence_url": "https://www.openstreetmap.org/copyright",
        "bounding_box": BOUNDING_BOX,
        "data_as_of": data_as_of,
        "extracted_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "tool": f"OSMnx {osmnx.__version__}, drivable streets, simplified",
    }
    write_road_map(ROAD_MAP_PATH, details, nodes, roads)
    print(f"Saved {len(nodes)} junctions and {len(roads)} one-way roads to {ROAD_MAP_PATH}")


def _edge_order(edge: tuple[int, int, int, Any]) -> tuple[int, int, int]:
    return edge[:3]


if __name__ == "__main__":
    main()
