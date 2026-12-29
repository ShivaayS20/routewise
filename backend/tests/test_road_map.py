import json
from dataclasses import replace
from itertools import pairwise
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.domain.models import CoordinateSystem, Location, ObjectiveMode, Scenario
from app.domain.models import UnservedReason as Reason
from app.main import create_app
from app.planner import Algorithm, run_planner
from app.routing.costs import PlanarCosts
from app.routing.osm_import import road_kind, road_speed, write_road_map
from app.routing.road_map import (
    MAX_SNAP_KILOMETRES,
    RoadMap,
    RoadMapError,
    kilometres_between,
    load_road_map,
    prepare_costs,
    snap_to_roads,
)
from app.routing.road_network import RoadCosts
from app.scenarios import SCENARIO_DIR, load_scenario
from tests.helpers import run_plan

# 0.001 degrees of latitude is about 111 m.
NODES = {"n1": (77.0, 28.0), "n2": (77.0, 28.001), "n3": (77.0, 28.002)}
DETAILS = {
    "name": "Test street",
    "attribution": "",
    "licence": "",
    "licence_url": "",
    "bounding_box": [77, 28, 78, 29],
    "data_as_of": "2026-01-01T00:00:00Z",
    "extracted_at": "2026-01-01T00:00:00Z",
    "tool": "",
}


def road(origin: str, destination: str, **changes: object) -> dict[str, object]:
    return {
        "origin": origin,
        "destination": destination,
        "kilometres": 0.12,
        "speed": 20,
        "kind": "residential",
        "name": "",
        "line": [NODES[origin], NODES[destination]],
        **changes,
    }


def save_map(tmp_path: Path, *roads: dict[str, object]) -> Path:
    path = tmp_path / "map.json"
    write_road_map(path, DETAILS, NODES, roads)
    return path


@pytest.fixture
def street(tmp_path: Path) -> RoadMap:
    """n1 to n2 and back, then n2 to n3 one way only."""
    return load_road_map(
        save_map(tmp_path, road("n1", "n2"), road("n2", "n1"), road("n2", "n3", speed=10))
    )


@pytest.fixture(scope="module")
def delhi() -> RoadMap:
    return load_road_map()


@pytest.fixture
def problems() -> Scenario:
    return load_scenario(SCENARIO_DIR / "delivery_problems.json")


def placed(tiny: Scenario, *latitudes: float) -> Scenario:
    """Put the depot at n1 and the first orders due north of it."""
    orders = [
        replace(order, location=Location(77.0, latitude))
        for order, latitude in zip(tiny.orders, latitudes, strict=False)
    ]
    return replace(
        tiny,
        coordinate_system=CoordinateSystem.GEOGRAPHIC,
        depot=replace(tiny.depot, location=Location(77.0, 28.0)),
        orders=tuple(orders),
    )


def test_road_distance_and_speed_become_kilometres_and_minutes(
    tiny: Scenario, street: RoadMap
) -> None:
    costs = prepare_costs(placed(tiny, 28.001, 28.002), street)
    leg = costs.between("depot", "B")
    assert leg
    # 0.12 km at 20 km/h is 0.36 minutes, and at 10 km/h it is 0.72.
    assert leg.distance == pytest.approx(0.24)
    assert leg.duration == pytest.approx(1.08)
    assert costs.between("B", "depot") is None


def test_locations_go_to_the_nearest_junction_up_to_a_limit(
    tiny: Scenario, street: RoadMap
) -> None:
    limit = MAX_SNAP_KILOMETRES / 111.195
    scenario = placed(tiny, 28.0014, 28.002 + limit * 0.999, 28.002 + limit * 1.001)
    assert snap_to_roads(scenario, street) == {"depot": "n1", "A": "n2", "B": "n3"}


def test_unplaced_orders_are_reported_and_an_unplaced_depot_is_an_error(
    tiny: Scenario, street: RoadMap
) -> None:
    scenario = placed(tiny, 28.001, 29)
    costs = prepare_costs(scenario, street)
    assert costs.between("depot", "B") is None
    run = run_planner(
        scenario, costs, Algorithm.NEAREST_FEASIBLE, ObjectiveMode.OPERATIONAL_DISTANCE
    )
    assert [(o.order_id, o.reason) for o in run.plan.unserved] == [("B", Reason.INVALID_COORDINATE)]

    lost = replace(scenario, depot=replace(scenario.depot, location=Location(77, 29)))
    with pytest.raises(RoadMapError, match="the depot is more than 200 m from every road"):
        prepare_costs(lost, street)


def test_planar_scenarios_keep_straight_lines(tiny: Scenario, street: RoadMap) -> None:
    assert isinstance(prepare_costs(tiny, street), PlanarCosts)


@pytest.mark.parametrize(
    ("changes", "message"),
    [
        ({"line": [NODES["n1"], NODES["n3"]]}, "does not join its junctions"),
        ({"line": [NODES["n1"]]}, "does not join its junctions"),
        ({"destination": "n9"}, "does not join its junctions"),
        ({"speed": 0}, "has no speed"),
        ({"speed": "fast"}, "speed"),
    ],
)
def test_damaged_maps_are_rejected(
    tmp_path: Path, changes: dict[str, object], message: str
) -> None:
    with pytest.raises(RoadMapError, match=message):
        load_road_map(save_map(tmp_path, {**road("n1", "n2"), **changes}))


def test_street_tags_decide_kind_and_speed() -> None:
    assert road_kind({"highway": "primary_link"}) == "primary"
    assert road_kind({"highway": ["secondary", "living_street"]}) == "living_street"
    assert road_kind({"highway": "busway"}) is None
    assert road_kind({"highway": "primary", "access": ["no", "permissive"]}) is None
    assert road_kind({}) is None
    assert road_speed("primary", {}) == 35
    assert road_speed("primary", {"maxspeed": "50"}) == 35
    assert road_speed("primary", {"maxspeed": ["50", "30"]}) == 30
    assert road_speed("primary", {"maxspeed": "signals"}) == 35


def test_bundled_map_is_complete_and_credited(delhi: RoadMap) -> None:
    assert delhi.attribution == "© OpenStreetMap contributors"
    assert "ODbL" in delhi.licence
    west, south, east, north = delhi.bounding_box
    assert all(west <= x <= east and south <= y <= north for x, y in delhi.nodes.values())

    # Every junction reaches every other if one reaches all of them and all of them reach it.
    start = next(iter(delhi.nodes))
    backwards = replace(
        delhi,
        roads=tuple(replace(r, origin=r.destination, destination=r.origin) for r in delhi.roads),
    )
    for road_map in (delhi, backwards):
        reached = road_map.network().fastest_paths(start, delhi.nodes).travel
        assert reached.keys() == delhi.nodes.keys()


def test_bundled_road_lengths_match_their_shapes(delhi: RoadMap) -> None:
    for mapped in delhi.roads:
        points = [Location(*point) for point in mapped.line]
        drawn = sum(kilometres_between(a, b) for a, b in pairwise(points))
        assert mapped.kilometres == pytest.approx(drawn, rel=0.01, abs=0.001)


def test_delhi_scenario_follows_roads_and_explains_every_problem(
    delhi: RoadMap, problems: Scenario
) -> None:
    costs = prepare_costs(problems, delhi)
    assert isinstance(costs, RoadCosts)
    places = {problems.depot.id: problems.depot.location}
    places |= {o.id: o.location for o in problems.orders if costs.is_located(o.id)}
    longer = 0
    for origin, start in places.items():
        for destination, end in places.items():
            leg = costs.between(origin, destination)
            assert leg
            # Each end may have been moved to a junction by up to the limit.
            straight = kilometres_between(start, end)
            assert leg.distance >= straight - 2 * MAX_SNAP_KILOMETRES
            longer += leg.distance > straight * 1.1
    assert longer > len(places)
    assert costs.between("D1", "D2") != costs.between("D2", "D1")

    run = run_planner(
        problems, costs, Algorithm.CLARKE_WRIGHT_LOCAL_SEARCH, ObjectiveMode.OPERATIONAL_DISTANCE
    )
    assert {o.order_id: o.reason for o in run.plan.unserved} == {
        "D6": Reason.CAPACITY,
        "D7": Reason.TIME_WINDOW,
        "D8": Reason.INVALID_COORDINATE,
        "D9": Reason.NO_FEASIBLE_INSERTION,
    }


def test_api_plans_the_delhi_scenario_on_roads(delhi: RoadMap, problems: Scenario) -> None:
    client = TestClient(create_app())
    body = run_plan(client, scenario_id=problems.id)["result"]
    costs = prepare_costs(problems, delhi)
    assert len(body["route_paths"]) == len(body["plan"]["routes"])
    first = body["plan"]["routes"][0]
    leg = costs.between("depot", first["stops"][0]["order_id"])
    assert leg
    assert first["stops"][0]["arrival"] == leg.duration


def test_damaged_map_stops_startup(tmp_path: Path) -> None:
    path = tmp_path / "map.json"
    path.write_text(json.dumps({"name": "Empty"}), encoding="utf-8")
    with pytest.raises(RoadMapError):
        create_app(road_map_path=path)
