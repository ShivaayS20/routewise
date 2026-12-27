"""Turn zone forecasts into order demand, so that the same planner can use them."""

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import date
from fractions import Fraction
from math import floor

from app.domain.models import Plan, Scenario
from app.forecasting.demand import (
    HISTORY_DIR,
    DemandHistory,
    Zone,
    aggregate,
    customer_zones,
    load_past_orders,
)
from app.forecasting.moving_average import (
    TEST_DAYS,
    VALIDATION_DAYS,
    choose_method,
    forecast_next_day,
    score_overall,
    split_days,
)


@dataclass(frozen=True, slots=True)
class ZoneDemand:
    zone: Zone
    planned: float
    forecast: float


@dataclass(frozen=True, slots=True)
class DemandForecast:
    """Forecast demand for the day after the history ends.

    `test_wape` is the method's error on past test days. `order_demand` is in whole units.
    """

    day: date
    method: str
    test_wape: float
    zones: tuple[ZoneDemand, ...]
    order_demand: Mapping[str, int]


def forecast_demand(scenario: Scenario, history: DemandHistory) -> DemandForecast:
    split = split_days(history.days, VALIDATION_DAYS, TEST_DAYS)
    method = choose_method(history, split.validation)
    zone_by_order = customer_zones(scenario)
    zones = []
    order_demand: dict[str, int] = {}
    for zone, forecast in forecast_next_day(method, history).items():
        orders = [order for order in scenario.orders if zone_by_order[order.id] is zone]
        planned = [order.demand for order in orders]
        shares = share_out(forecast, planned)
        if 0 in shares:
            raise ValueError(f"the {zone} forecast is too low to give every order some demand")
        order_demand |= {order.id: share for order, share in zip(orders, shares, strict=True)}
        zones.append(ZoneDemand(zone, sum(planned), sum(shares)))
    return DemandForecast(
        day=history.date_of(history.days),
        method=method.name,
        test_wape=score_overall(method, history, split.test).wape,
        zones=tuple(zones),
        order_demand=order_demand,
    )


def load_forecasts(scenarios: Iterable[Scenario]) -> dict[str, DemandForecast]:
    """Forecast every scenario that has a file named `<scenario id>_history.csv`."""
    forecasts = {}
    for scenario in scenarios:
        path = HISTORY_DIR / f"{scenario.id}_history.csv"
        if path.exists():
            history = aggregate(load_past_orders(path), customer_zones(scenario))
            forecasts[scenario.id] = forecast_demand(scenario, history)
    return forecasts


def share_out(total: float, weights: Sequence[float]) -> list[int]:
    """Split a total, rounded to whole units, in proportion to the weights.

    Each share is rounded down. The units left over go to the largest remainders, earliest first.
    """
    units = round(total)
    if sum(weights) <= 0:
        raise ValueError("demand can only be shared between orders that have some planned demand")
    # Fractions keep equal remainders equal, so rounding errors cannot decide who gets a unit.
    parts = [Fraction(weight) for weight in weights]
    exact = [units * part / sum(parts) for part in parts]
    shares = [floor(share) for share in exact]
    by_remainder = sorted(range(len(exact)), key=lambda i: shares[i] - exact[i])
    for index in by_remainder[: units - sum(shares)]:
        shares[index] += 1
    return shares


def with_forecast(scenario: Scenario, forecast: DemandForecast) -> Scenario:
    """Return the scenario with forecast demand. Everything else about it stays the same."""
    orders = (replace(order, demand=forecast.order_demand[order.id]) for order in scenario.orders)
    return replace(scenario, orders=tuple(orders))


def overloaded_vehicles(expected: Scenario, plan: Plan) -> tuple[str, ...]:
    """Return the vehicles that could not carry their routes if demand were as in `expected`."""
    demand = {order.id: order.demand for order in expected.orders}
    capacity = {vehicle.id: vehicle.capacity for vehicle in expected.vehicles}
    return tuple(
        route.vehicle_id
        for route in plan.routes
        if sum(demand[stop.order_id] for stop in route.stops) > capacity[route.vehicle_id]
    )
