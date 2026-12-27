from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app import planner
from app.main import create_app
from app.optimization.baseline import nearest_feasible
from app.optimization.evaluation import Problem, StepResult
from app.planner import Algorithm
from app.scenarios import SCENARIO_DIR, InvalidScenarioError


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
    response = client.post("/api/plans", json={"scenario_id": "tiny"})
    assert response.status_code == 200
    body = response.json()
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
    response = client.post("/api/plans", json={"scenario_id": "tiny"})
    assert response.status_code == 500
    assert "failed validation" in response.json()["detail"]


def test_malformed_scenario_file_stops_startup(tmp_path: Path) -> None:
    valid = (SCENARIO_DIR / "tiny.json").read_text(encoding="utf-8")
    (tmp_path / "bad.json").write_text(valid.replace('"demand": 4', '"demand": -4'), "utf-8")
    with pytest.raises(InvalidScenarioError, match="demand must be positive"):
        create_app(tmp_path)
