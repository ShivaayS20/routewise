"""Past demand, grouped by delivery zone and day."""

import csv
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import date, timedelta
from enum import StrEnum
from pathlib import Path

from app.domain.models import Location, Scenario

HISTORY_DIR = Path(__file__).resolve().parents[2] / "data" / "forecasting"
HISTORY_PATH = HISTORY_DIR / "central_delhi_history.csv"


class Zone(StrEnum):
    """The four areas around the depot."""

    NORTH_WEST = "north_west"
    NORTH_EAST = "north_east"
    SOUTH_WEST = "south_west"
    SOUTH_EAST = "south_east"


@dataclass(frozen=True, slots=True)
class PastOrder:
    day: date
    customer_id: str
    demand: int


@dataclass(frozen=True, slots=True)
class DemandHistory:
    """Daily totals without gaps: `demand[zone][n]` is the total `n` days after `first_day`."""

    first_day: date
    demand: Mapping[Zone, tuple[int, ...]]

    @property
    def days(self) -> int:
        return len(next(iter(self.demand.values())))

    def date_of(self, index: int) -> date:
        return self.first_day + timedelta(days=index)


class DemandHistoryError(ValueError):
    pass


def zone_of(location: Location, depot: Location) -> Zone:
    """Places level with the depot count as north, and places directly above or below as east."""
    if location.y >= depot.y:
        return Zone.NORTH_EAST if location.x >= depot.x else Zone.NORTH_WEST
    return Zone.SOUTH_EAST if location.x >= depot.x else Zone.SOUTH_WEST


def customer_zones(scenario: Scenario) -> dict[str, Zone]:
    depot = scenario.depot.location
    return {order.id: zone_of(order.location, depot) for order in scenario.orders}


def load_past_orders(path: Path = HISTORY_PATH) -> list[PastOrder]:
    with path.open(encoding="utf-8", newline="") as file:
        rows = csv.DictReader(file)
        orders = []
        for row in rows:
            try:
                order = PastOrder(
                    date.fromisoformat(row["date"]), row["customer_id"], int(row["demand"])
                )
            except (KeyError, TypeError, ValueError) as error:
                raise DemandHistoryError(f"{path.name} line {rows.line_num}: {error}") from error
            orders.append(order)
    return orders


def aggregate(orders: Iterable[PastOrder], zones: Mapping[str, Zone]) -> DemandHistory:
    """Add up demand from the first to the last day. A zone without orders on a day had none."""
    orders = list(orders)
    if not orders:
        raise DemandHistoryError("the history has no orders")
    first = min(order.day for order in orders)
    days = (max(order.day for order in orders) - first).days + 1
    totals = {zone: [0] * days for zone in Zone}
    for order in orders:
        if order.customer_id not in zones:
            raise DemandHistoryError(f"unknown customer {order.customer_id} on {order.day}")
        if order.demand <= 0:
            raise DemandHistoryError(
                f"customer {order.customer_id} on {order.day}: demand must be positive"
            )
        totals[zones[order.customer_id]][(order.day - first).days] += order.demand
    return DemandHistory(first, {zone: tuple(daily) for zone, daily in totals.items()})
