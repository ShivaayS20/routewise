from collections import defaultdict
from dataclasses import replace
from random import Random

import pytest
from fastapi.testclient import TestClient

from app.domain.models import ObjectiveMode, Plan, Scenario
from app.domain.objective import LoadSummary, measure_load
from app.forecasting.demand import Zone, customer_zones
from app.forecasting.moving_average import MovingAverage, forecast_next_day
from app.forecasting.planning import (
    DemandForecast,
    forecast_demand,
    load_forecasts,
    overloaded_vehicles,
    share_out,
    with_forecast,
)
from app.forecasting.report import load_demand_history
from app.main import create_app
from app.planner import Algorithm, run_planner
from app.routing.costs import PlanarCosts
from app.scenarios import SCENARIO_DIR, load_scenario
from tests.helpers import run_plan


@pytest.fixture(scope="module")
def client() -> TestClient:
    return TestClient(create_app())


@pytest.fixture(scope="module")
def customers() -> Scenario:
    return load_scenario(SCENARIO_DIR / "central_delhi.json")


@pytest.fixture(scope="module")
def forecast(customers: Scenario) -> DemandForecast:
    return forecast_demand(customers, load_demand_history())


def test_shares_by_hand() -> None:
    # 10 units over weights 1, 1 and 4 are 1.67, 1.67 and 6.67: two spare units go to the first two.
    assert share_out(10.4, [1, 1, 4]) == [2, 2, 6]
    assert share_out(7, [3, 4]) == [3, 4]
    with pytest.raises(ValueError, match="only be shared"):
        share_out(5, [0, 0])


@pytest.mark.parametrize("seed", range(20))
def test_shares_add_up_and_stay_close_to_proportional(seed: int) -> None:
    rng = Random(seed)
    weights = [rng.randint(1, 15) for _ in range(rng.randint(1, 20))]
    total = rng.uniform(0, 300)
    shares = share_out(total, weights)
    assert sum(shares) == round(total)
    for share, weight in zip(shares, weights, strict=True):
        assert abs(share - round(total) * weight / sum(weights)) < 1


def test_order_demand_adds_up_to_each_zone_forecast(
    customers: Scenario, forecast: DemandForecast
) -> None:
    history = load_demand_history()
    expected = forecast_next_day(MovingAverage(8, step=7), history)
    zones = customer_zones(customers)
    totals: defaultdict[Zone, int] = defaultdict(int)
    for order_id, demand in forecast.order_demand.items():
        totals[zones[order_id]] += demand
    assert totals == {zone: round(value) for zone, value in expected.items()}
    assert [(area.zone, area.forecast) for area in forecast.zones] == list(totals.items())
    assert sum(area.planned for area in forecast.zones) == sum(o.demand for o in customers.orders)
    assert forecast.day == history.date_of(history.days)


def test_only_demand_changes(customers: Scenario, forecast: DemandForecast) -> None:
    expected = with_forecast(customers, forecast)
    assert expected != customers
    demand = {order.id: order.demand for order in customers.orders}
    restored = tuple(replace(order, demand=demand[order.id]) for order in expected.orders)
    assert replace(expected, orders=restored) == customers


def test_forecast_too_small_to_share_is_rejected(customers: Scenario) -> None:
    history = load_demand_history()
    tiny = replace(
        history, demand={zone: tuple(1 for _ in daily) for zone, daily in history.demand.items()}
    )
    with pytest.raises(ValueError, match="too low to give every order"):
        forecast_demand(customers, tiny)


def test_only_scenarios_with_a_history_are_forecast(tiny: Scenario, customers: Scenario) -> None:
    assert list(load_forecasts([tiny, customers])) == [customers.id]


def test_load_summary_and_overloads_by_hand(tiny: Scenario, best_tiny_plan: Plan) -> None:
    assert measure_load(tiny, best_tiny_plan) == LoadSummary(12, 0, 0.75)
    assert overloaded_vehicles(tiny, best_tiny_plan) == ()
    # V1 carries B and C with 4 units each and has room for exactly 8.
    more = replace(
        tiny, orders=tuple(replace(o, demand=5 if o.id == "B" else o.demand) for o in tiny.orders)
    )
    assert overloaded_vehicles(more, best_tiny_plan) == ("V1",)
    heavy = replace(tiny, orders=tuple(replace(o, demand=9) for o in tiny.orders))
    run = run_planner(
        heavy, PlanarCosts(heavy), Algorithm.NEAREST_FEASIBLE, ObjectiveMode.OPERATIONAL_DISTANCE
    )
    assert measure_load(heavy, run.plan) == LoadSummary(0, 27, 0)


def test_api_compares_planned_and_forecast_demand(
    client: TestClient, customers: Scenario, forecast: DemandForecast
) -> None:
    detail = client.get("/api/scenarios/central_delhi").json()
    assert detail["forecast"]["order_demand"] == forecast.order_demand
    assert client.get("/api/scenarios/tiny").json()["forecast"] is None

    first, second = (
        run_plan(client, scenario_id=customers.id, algorithm="clarke_wright", demand=demand)
        for demand in ("planned", "forecast")
    )
    planned, expected = first["result"], second["result"]
    assert planned["plan"] != expected["plan"]
    assert expected["load"]["served_demand"] == sum(forecast.order_demand.values())
    for result, demand in (
        (planned, {order.id: order.demand for order in customers.orders}),
        (expected, forecast.order_demand),
    ):
        for route in result["plan"]["routes"]:
            assert route["stops"][-1]["cumulative_load"] == sum(
                demand[stop["order_id"]] for stop in route["stops"]
            )
    ids = {"first_id": first["id"], "second_id": second["id"]}
    body = client.post("/api/plans/compare", json=ids).json()
    assert body["same_deliveries"] is False
    assert body["distance_change"] is body["duration_change"] is None
    assert body["overloaded_vehicles"] == [
        route["vehicle_id"]
        for route in planned["plan"]["routes"]
        if sum(forecast.order_demand[stop["order_id"]] for stop in route["stops"]) > 80
    ]
    assert body["overloaded_vehicles"]


def test_api_explains_a_missing_history(client: TestClient) -> None:
    response = client.post("/api/plans", json={"scenario_id": "tiny", "demand": "forecast"})
    assert response.status_code == 409
    assert "no demand history" in response.json()["detail"]
