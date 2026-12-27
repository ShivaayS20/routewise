"""Make the demonstration demand history. Every number is invented, not real customer demand.

The saved file is bundled, so this is only needed after changing the settings below.
Usage, from `backend`: python -m app.forecasting.demo_history
"""

from datetime import date, timedelta
from pathlib import Path
from random import Random

from app.domain.models import Scenario
from app.forecasting.demand import HISTORY_PATH, PastOrder, Zone, customer_zones
from app.scenarios import SCENARIO_DIR, load_scenario

SEED = 13
FIRST_DAY = date(2026, 6, 29)  # A Monday.
DAYS = 24 * 7

NO_ORDER_CHANCE = 0.1
DAILY_GROWTH = 0.0006
VARIATION = 0.25

# How busy each weekday is, from Monday to Sunday. Markets lie north of the depot, offices south.
MARKET_WEEK = (0.95, 0.95, 1.0, 1.05, 1.15, 1.2, 0.6)
OFFICE_WEEK = (1.15, 1.15, 1.15, 1.1, 1.0, 0.65, 0.45)
WEEKS = {
    Zone.NORTH_WEST: MARKET_WEEK,
    Zone.NORTH_EAST: MARKET_WEEK,
    Zone.SOUTH_WEST: OFFICE_WEEK,
    Zone.SOUTH_EAST: OFFICE_WEEK,
}


def build_history(scenario: Scenario) -> list[PastOrder]:
    """Vary each customer's planned demand by weekday, slow growth and chance."""
    rng = Random(SEED)
    zones = customer_zones(scenario)
    orders = []
    for index in range(DAYS):
        day = FIRST_DAY + timedelta(days=index)
        growth = 1 + DAILY_GROWTH * index
        for customer in scenario.orders:
            if rng.random() < NO_ORDER_CHANCE:
                continue
            usual = customer.demand * WEEKS[zones[customer.id]][day.weekday()] * growth
            demand = max(1, round(usual * rng.lognormvariate(0, VARIATION)))
            orders.append(PastOrder(day, customer.id, demand))
    return orders


def write_history(orders: list[PastOrder], path: Path) -> None:
    lines = ["date,customer_id,demand"]
    lines += [f"{order.day},{order.customer_id},{order.demand}" for order in orders]
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")


def main() -> None:
    orders = build_history(load_scenario(SCENARIO_DIR / "central_delhi.json"))
    write_history(orders, HISTORY_PATH)
    print(f"Saved {len(orders)} orders to {HISTORY_PATH}")


if __name__ == "__main__":
    main()
