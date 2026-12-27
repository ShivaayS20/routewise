import json
from dataclasses import replace
from itertools import pairwise

import pytest
from fastapi.testclient import TestClient

from app import main
from app.demo_scenario import build_scenario
from app.domain.models import Location, ObjectiveMode, Plan, Scenario
from app.main import create_app
from app.optimization.alns import SearchSettings
from app.planner import Algorithm, PlanRun, run_planner
from app.routing.geometry import RoutePathError, street_map, trace_routes
from app.routing.road_map import (
    MAX_SNAP_KILOMETRES,
    ROAD_MAP_PATH,
    RoadMap,
    kilometres_between,
    load_road_map,
    prepare_costs,
)
from app.routing.road_network import Road, RoadCosts, RoadNetwork
from app.scenarios import SCENARIO_DIR, load_scenario

DISTANCE = ObjectiveMode.OPERATIONAL_DISTANCE
Segment = tuple[tuple[float, float], tuple[float, float]]


@pytest.fixture(scope="module")
def delhi() -> RoadMap:
    return load_road_map()


@pytest.fixture(scope="module")
def scenario() -> Scenario:
    return load_scenario(SCENARIO_DIR / "central_delhi.json")


@pytest.fixture(scope="module")
def costs(scenario: Scenario, delhi: RoadMap) -> RoadCosts:
    prepared = prepare_costs(scenario, delhi)
    assert isinstance(prepared, RoadCosts)
    return prepared


@pytest.fixture(scope="module")
def runs(scenario: Scenario, costs: RoadCosts) -> dict[Algorithm, PlanRun]:
    search = SearchSettings(rounds=200)
    return {method: run_planner(scenario, costs, method, DISTANCE, search) for method in Algorithm}


def test_roads_to_a_node_are_the_ones_behind_its_travel() -> None:
    slow, fast, last = (
        Road("a", "b", 5, 9, id=1),
        Road("a", "b", 7, 5, id=2),
        Road("b", "c", 1, 1, id=3),
    )
    paths = RoadNetwork([slow, fast, last]).fastest_paths("a", ["a", "c"])
    assert paths.roads_to("c") == (fast, last)
    assert paths.roads_to("a") == ()


def test_demo_scenario_is_bundled_as_built(scenario: Scenario, delhi: RoadMap) -> None:
    assert build_scenario(delhi) == scenario
    assert scenario.is_demonstration_data
    assert 40 <= len(scenario.orders) <= 80
    assert len(scenario.vehicles) >= 5


def test_every_method_serves_the_demo_and_improvement_shortens_it(
    runs: dict[Algorithm, PlanRun],
) -> None:
    assert all(run.objective.unserved_orders == 0 for run in runs.values())
    baseline, savings, two_opt, full, adaptive = (
        runs[method].objective.distance for method in Algorithm
    )
    assert adaptive <= full < two_opt < savings < baseline


@pytest.mark.parametrize("method", Algorithm)
def test_paths_follow_streets_through_every_stop(
    scenario: Scenario,
    costs: RoadCosts,
    delhi: RoadMap,
    runs: dict[Algorithm, PlanRun],
    method: Algorithm,
) -> None:
    raw = json.loads(ROAD_MAP_PATH.read_bytes())
    drivable: set[Segment] = {
        (tuple(start), tuple(end)) for road in raw["roads"] for start, end in pairwise(road["line"])
    }
    location = {order.id: order.location for order in scenario.orders}
    plan = runs[method].plan
    paths = trace_routes(scenario, plan, costs, delhi)
    assert [path.vehicle_id for path in paths] == [route.vehicle_id for route in plan.routes]
    for route, path in zip(plan.routes, paths, strict=True):
        assert len(path.legs) == len(route.stops) + 1
        assert path.legs[0][0] == path.legs[-1][-1]
        assert all(before[-1] == after[0] for before, after in pairwise(path.legs))
        segments = [pair for leg in path.legs for pair in pairwise(leg)]
        assert drivable.issuperset(segments)
        drawn = sum(kilometres_between(_at(a), _at(b)) for a, b in segments)
        assert drawn == pytest.approx(route.distance, rel=0.01)
        for stop, leg in zip(route.stops, path.legs, strict=False):
            assert kilometres_between(location[stop.order_id], _at(leg[-1])) <= MAX_SNAP_KILOMETRES


def _at(point: tuple[float, float]) -> Location:
    return Location(*point)


def test_paths_that_do_not_match_the_plan_are_rejected(
    scenario: Scenario, costs: RoadCosts, delhi: RoadMap, runs: dict[Algorithm, PlanRun]
) -> None:
    plan = runs[Algorithm.CLARKE_WRIGHT].plan
    first, *others = plan.routes

    def trace(changed: Plan, road_map: RoadMap = delhi) -> None:
        trace_routes(scenario, changed, costs, road_map)

    longer = replace(first, distance=first.distance + 0.001)
    with pytest.raises(RoutePathError, match="but the plan says"):
        trace(replace(plan, routes=(longer, *others)))
    with pytest.raises(RoutePathError, match="break"):
        trace(plan, replace(delhi, roads=delhi.roads[::-1]))


def test_streets_are_drawn_once(delhi: RoadMap) -> None:
    streets = street_map(delhi).streets
    lines = {street.line for street in streets}
    assert len(lines) == len(streets)
    assert not any(line[::-1] in lines for line in lines if line != line[::-1])
    assert all(road.line in lines or road.line[::-1] in lines for road in delhi.roads)


def test_api_returns_paths_only_for_real_roads(monkeypatch: pytest.MonkeyPatch) -> None:
    client = TestClient(create_app(), raise_server_exceptions=False)
    assert client.get("/api/road-map").json()["attribution"] == "© OpenStreetMap contributors"
    body = client.post("/api/plans", json={"scenario_id": "central_delhi"}).json()
    assert [len(path["legs"]) for path in body["route_paths"]] == [
        len(route["stops"]) + 1 for route in body["plan"]["routes"]
    ]
    tiny = client.post("/api/plans", json={"scenario_id": "tiny"}).json()
    assert tiny["route_paths"] is None

    def fail(*_: object) -> None:
        raise RoutePathError("broken")

    monkeypatch.setattr(main, "trace_routes", fail)
    response = client.post("/api/plans", json={"scenario_id": "central_delhi"})
    assert response.status_code == 500
    assert "failed validation" in response.json()["detail"]
