import csv
import json
from dataclasses import replace
from datetime import time
from io import StringIO

import pytest
from fastapi.testclient import TestClient
from pydantic import TypeAdapter

from app.domain.models import Plan, Scenario, UnservedOrder, UnservedReason
from app.domain.plan_validation import validate_plan
from app.export import COLUMNS, plan_csv
from app.main import create_app
from app.planner import Algorithm
from app.routing.road_map import ROAD_MAP_PATH, load_road_map, prepare_costs
from tests.helpers import run_plan


@pytest.fixture(scope="module")
def client() -> TestClient:
    return TestClient(create_app())


def rows_of(text: str) -> list[dict[str, str]]:
    return list(csv.DictReader(StringIO(text)))


def test_csv_lists_the_hand_worked_plan(tiny: Scenario, best_tiny_plan: Plan) -> None:
    rows = rows_of(plan_csv(tiny, best_tiny_plan))
    assert tuple(rows[0]) == COLUMNS
    assert [(row["row"], row["vehicle_id"], row["stop"], row["place_id"]) for row in rows] == [
        ("start", "V1", "", "depot"),
        ("stop", "V1", "1", "B"),
        ("stop", "V1", "2", "C"),
        ("return", "V1", "", "depot"),
        ("start", "V2", "", "depot"),
        ("stop", "V2", "1", "A"),
        ("return", "V2", "", "depot"),
    ]
    second = rows[2]
    assert [second[f"{name}_clock"] for name in ("arrival", "service_start", "departure")] == [
        "08:18",
        "08:20",
        "08:22",
    ]
    numbers = [float(second[name]) for name in ("arrival_minutes", "demand", "load_used")]
    assert numbers == [18, 4, 8]
    assert (rows[3]["arrival_clock"], rows[3]["departure_clock"]) == ("08:30", "")


def test_csv_handles_unserved_orders_midnight_and_no_clock(
    tiny: Scenario, best_tiny_plan: Plan
) -> None:
    plan = replace(best_tiny_plan, unserved=(UnservedOrder("A", UnservedReason.CAPACITY),))
    last = rows_of(plan_csv(tiny, plan))[-1]
    assert (last["row"], last["place_id"], last["unserved_reason"]) == ("unserved", "A", "capacity")
    assert last["vehicle_id"] == last["arrival_minutes"] == ""
    late = rows_of(plan_csv(replace(tiny, starts_at=time(23, 50)), plan))
    assert late[2]["arrival_clock"] == "00:08"
    assert rows_of(plan_csv(replace(tiny, starts_at=None), plan))[2]["arrival_clock"] == ""


@pytest.mark.parametrize("algorithm", Algorithm)
@pytest.mark.parametrize("demand", ["planned", "forecast"])
def test_downloads_match_the_stored_plan(
    client: TestClient, algorithm: Algorithm, demand: str
) -> None:
    job = run_plan(client, scenario_id="central_delhi", algorithm=algorithm, demand=demand)
    assert job["status"] == "finished"
    assert client.get(f"/api/plans/{job['id']}").json() == job
    url = f"/api/plans/{job['id']}/export"
    plan = job["result"]["plan"]

    exported = client.get(url, params={"format": "json"})
    assert exported.headers["content-disposition"].endswith('.json"')
    body = exported.json()
    assert body["result"] == job["result"]
    assert (body["run_id"], body["request"]) == (job["id"], job["request"])
    assert "OpenStreetMap" in body["map_credit"]

    # The file alone is enough to validate the plan again.
    scenario = TypeAdapter(Scenario).validate_json(json.dumps(body["scenario"]))
    rebuilt = TypeAdapter(Plan).validate_json(json.dumps(body["result"]["plan"]))
    costs = prepare_costs(scenario, load_road_map(ROAD_MAP_PATH))
    assert validate_plan(scenario, rebuilt, costs) == []

    table = client.get(url, params={"format": "csv"})
    assert table.headers["content-type"].startswith("text/csv")
    every_row = rows_of(table.text)
    assert [
        (row["place_id"], row["unserved_reason"]) for row in every_row if row["row"] == "unserved"
    ] == [(order["order_id"], order["reason"]) for order in plan["unserved"]]
    rows = [row for row in every_row if row["row"] == "stop"]
    stops = [(route["vehicle_id"], stop) for route in plan["routes"] for stop in route["stops"]]
    assert len(rows) == len(stops) == 60 - len(plan["unserved"])
    demands = {order.id: order.demand for order in scenario.orders}
    for row, (vehicle, stop) in zip(rows, stops, strict=True):
        assert (row["vehicle_id"], row["place_id"]) == (vehicle, stop["order_id"])
        assert float(row["demand"]) == demands[stop["order_id"]]
        assert [
            float(row[name])
            for name in (
                "arrival_minutes",
                "service_start_minutes",
                "departure_minutes",
                "load_used",
            )
        ] == [stop[name] for name in ("arrival", "service_start", "departure", "cumulative_load")]


def test_export_needs_a_finished_plan_and_a_known_format(client: TestClient) -> None:
    assert client.get("/api/plans/none/export", params={"format": "csv"}).status_code == 404
    job = run_plan(client, scenario_id="tiny")
    url = f"/api/plans/{job['id']}/export"
    assert client.get(url, params={"format": "pdf"}).status_code == 422
    assert client.get(url, params={"format": "json"}).json()["map_credit"] is None
