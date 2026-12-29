"""Turn a finished plan into a spreadsheet file. Numbers keep their full precision."""

import csv
from datetime import datetime, time, timedelta
from io import StringIO
from math import floor

from app.domain.models import Plan, Scenario

COLUMNS = (
    "row",
    "vehicle_id",
    "stop",
    "place_id",
    "x",
    "y",
    "arrival_clock",
    "service_start_clock",
    "departure_clock",
    "arrival_minutes",
    "service_start_minutes",
    "departure_minutes",
    "demand",
    "load_used",
    "unserved_reason",
)


def plan_csv(scenario: Scenario, plan: Plan) -> str:
    """List each vehicle's start, stops and return in driving order, then the unserved orders.

    Minutes count from the scenario start. Clock times are rounded to the minute, and are empty if
    the scenario has no start time. `x` and `y` are longitude and latitude on real roads.
    """
    text = StringIO()
    writer = csv.DictWriter(text, COLUMNS, restval="")
    writer.writeheader()
    orders = {order.id: order for order in scenario.orders}
    depot = scenario.depot
    at_depot = {"place_id": depot.id, "x": depot.location.x, "y": depot.location.y}

    def times(**minutes: float) -> dict[str, float | str]:
        return {f"{name}_minutes": value for name, value in minutes.items()} | {
            f"{name}_clock": _clock(value, scenario.starts_at) for name, value in minutes.items()
        }

    for route in plan.routes:
        vehicle = {"vehicle_id": route.vehicle_id}
        writer.writerow(
            {"row": "start", **vehicle, **at_depot, **times(departure=route.depot_departure)}
        )
        for number, stop in enumerate(route.stops, start=1):
            order = orders[stop.order_id]
            writer.writerow(
                {
                    "row": "stop",
                    **vehicle,
                    "stop": number,
                    "place_id": order.id,
                    "x": order.location.x,
                    "y": order.location.y,
                    **times(
                        arrival=stop.arrival,
                        service_start=stop.service_start,
                        departure=stop.departure,
                    ),
                    "demand": order.demand,
                    "load_used": stop.cumulative_load,
                }
            )
        writer.writerow(
            {"row": "return", **vehicle, **at_depot, **times(arrival=route.depot_return)}
        )
    for unserved in plan.unserved:
        order = orders[unserved.order_id]
        writer.writerow(
            {
                "row": "unserved",
                "place_id": order.id,
                "x": order.location.x,
                "y": order.location.y,
                "demand": order.demand,
                "unserved_reason": unserved.reason,
            }
        )
    return text.getvalue()


def _clock(minutes: float, starts_at: time | None) -> str:
    if starts_at is None:
        return ""
    # The date is arbitrary: only the time of day is used.
    moment = datetime.combine(datetime(2000, 1, 1), starts_at) + timedelta(
        minutes=floor(minutes + 0.5)
    )
    return f"{moment:%H:%M}"
