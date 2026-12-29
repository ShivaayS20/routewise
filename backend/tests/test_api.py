from pathlib import Path
from time import monotonic

import pytest
from fastapi.testclient import TestClient

from app import jobs, planner
from app.benchmarks.report import REPORT_PATH
from app.main import create_app
from app.optimization.baseline import nearest_feasible
from app.optimization.evaluation import Problem, StepResult
from app.planner import Algorithm
from app.scenarios import SCENARIO_DIR, InvalidScenarioError
from tests.helpers import run_plan


@pytest.fixture(scope="module")
def client() -> TestClient:
    return TestClient(create_app())


def test_health(client: TestClient) -> None:
    response = client.get("/api/health")
    assert (response.status_code, response.json()) == (200, {"status": "ok"})


def test_scenario_list(client: TestClient) -> None:
    [tiny] = [item for item in client.get("/api/scenarios").json() if item["id"] == "tiny"]
    assert (tiny["order_count"], tiny["vehicle_count"]) == (3, 2)
    assert tiny["is_demonstration_data"] is True


def test_scenario_detail(client: TestClient) -> None:
    body = client.get("/api/scenarios/tiny").json()
    assert body["starts_at"] == "08:00:00"
    assert body["orders"][1]["location"] == {"x": 6, "y": 8}


def test_plan(client: TestClient) -> None:
    job = run_plan(client, scenario_id="tiny")
    assert (job["status"], job["progress"], job["error"]) == ("finished", 1, None)
    assert job["request"]["algorithm"] == "nearest_feasible"
    body = job["result"]
    assert body["plan"]["algorithm"] == "nearest_feasible"
    assert body["plan"]["status"] == "feasible"
    assert body["plan"]["routes"][1]["stops"] == [
        {
            "order_id": "C",
            "arrival": 8,
            "service_start": 20,
            "departure": 22,
            "cumulative_load": 4,
        }
    ]
    assert body["objective"] == {
        "served_orders": 3,
        "unserved_orders": 0,
        "vehicles_used": 2,
        "distance": 40,
        "duration": 58,
    }
    assert body["search"] is None
    [step] = body["steps"]
    assert (step["name"], step["before"], step["moves"]) == ("nearest_feasible", None, None)
    assert step["after"] == body["objective"]
    assert body["runtime_seconds"] > 0


@pytest.mark.parametrize(
    "method_and_path", [("GET", "/api/scenarios/none"), ("POST", "/api/plans")]
)
def test_unknown_scenario(client: TestClient, method_and_path: tuple[str, str]) -> None:
    method, path = method_and_path
    body = {"scenario_id": "none"} if method == "POST" else None
    response = client.request(method, path, json=body)
    assert response.status_code == 404
    assert response.json() == {"detail": "Scenario 'none' does not exist."}


@pytest.mark.parametrize(
    ("body", "field"),
    [
        ({}, "scenario_id"),
        ({"scenario_id": "tiny", "algorithm": "magic"}, "algorithm"),
        ({"scenario_id": "tiny", "speed": 9}, "speed"),
    ],
)
def test_malformed_plan_request(client: TestClient, body: dict[str, object], field: str) -> None:
    response = client.post("/api/plans", json=body)
    assert response.status_code == 422
    assert response.json()["detail"][0]["loc"] == ["body", field]


def test_invalid_plan_is_never_returned(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    def repeat_first_route(problem: Problem) -> StepResult:
        return StepResult(nearest_feasible(problem).routes[:1] * 2)

    monkeypatch.setitem(
        planner._METHODS, Algorithm.NEAREST_FEASIBLE, planner.Method(repeat_first_route)
    )
    job = run_plan(client, scenario_id="tiny")
    assert (job["status"], job["result"]) == ("failed", None)
    assert "failed validation" in job["error"]
    export = client.get(f"/api/plans/{job['id']}/export", params={"format": "csv"})
    assert export.status_code == 409


def test_long_run_can_be_followed_and_cancelled(client: TestClient) -> None:
    request = {"scenario_id": "central_delhi", "algorithm": "adaptive_search"}
    job = client.post("/api/plans", json=request).json()
    assert job["status"] in ("queued", "running")
    url = f"/api/plans/{job['id']}"
    limit = monotonic() + 30
    while not job["progress"]:
        assert monotonic() < limit
        job = client.get(url).json()
    assert job["status"] == "running"
    assert 0 < job["progress"] < 1
    client.post(f"{url}/cancel")
    while job["status"] == "running":
        assert monotonic() < limit
        job = client.get(url).json()
    assert (job["status"], job["result"]) == ("cancelled", None)


def test_unknown_plan(client: TestClient) -> None:
    assert client.get("/api/plans/none").status_code == 404
    assert client.post("/api/plans/none/cancel").status_code == 404


def test_too_many_waiting_plans(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(jobs, "MAX_WAITING", 0)
    response = client.post("/api/plans", json={"scenario_id": "tiny"})
    assert response.status_code == 503
    assert "Too many plans" in response.json()["detail"]


def test_comparison_of_two_methods(client: TestClient) -> None:
    first, second = (
        run_plan(client, scenario_id="central_delhi", algorithm=method)
        for method in ("nearest_feasible", "clarke_wright")
    )
    ids = {"first_id": first["id"], "second_id": second["id"]}
    body = client.post("/api/plans/compare", json=ids).json()
    before, after = (job["result"]["objective"] for job in (first, second))
    assert body["same_deliveries"] is True
    assert body["distance_change"] == pytest.approx(after["distance"] / before["distance"] - 1)
    assert body["duration_change"] == pytest.approx(after["duration"] / before["duration"] - 1)
    assert body["overloaded_vehicles"] == []


def test_comparison_needs_the_same_scenario(client: TestClient) -> None:
    ids = [run_plan(client, scenario_id=name)["id"] for name in ("tiny", "central_delhi")]
    response = client.post("/api/plans/compare", json={"first_id": ids[0], "second_id": ids[1]})
    assert response.status_code == 409


def test_benchmarks_match_the_report(client: TestClient) -> None:
    methods = client.get("/api/benchmarks").json()["methods"]
    report = REPORT_PATH.read_text(encoding="utf-8")
    assert [method["method"] for method in methods][-2:] == ["Adaptive search", "OR-Tools, 30 s"]
    for method in methods:
        row = f"| {method['method']} | {method['fully_served_instances']} of 12 "
        assert row in report
        assert f"| {method['vehicles']} | {method['distance']:.2f} |" in report


def test_malformed_scenario_file_stops_startup(tmp_path: Path) -> None:
    valid = (SCENARIO_DIR / "tiny.json").read_text(encoding="utf-8")
    (tmp_path / "bad.json").write_text(valid.replace('"demand": 4', '"demand": -4'), "utf-8")
    with pytest.raises(InvalidScenarioError, match="demand must be positive"):
        create_app(tmp_path)
