"""Make the main demonstration scenario: invented orders along real Central Delhi streets.

The saved file is bundled, so this is only needed after changing the settings below.
Usage, from `backend`: python -m app.demo_scenario
"""

import json
from dataclasses import asdict
from datetime import time
from random import Random

from app.domain.models import CoordinateSystem, Depot, Location, Order, Scenario, Vehicle
from app.routing.road_map import RoadMap, kilometres_between, load_road_map
from app.scenarios import SCENARIO_DIR

SEED = 12
ORDERS = 60
VEHICLES = 8
CAPACITY = 80
SHIFT = 300  # 09:00 to 14:00

DEPOT = Location(77.2197, 28.6328)
STREET_KINDS = {"secondary", "tertiary", "unclassified", "residential"}
MIN_SPACING_KILOMETRES = 0.12
MAX_JUNCTION_KILOMETRES = 0.1

# Each window is start, end and how often it is drawn, in minutes after 09:00.
WINDOWS = [(0, SHIFT, 5), (0, 120, 2), (60, 180, 2), (120, 240, 2), (180, SHIFT, 1)]


def build_scenario(road_map: RoadMap) -> Scenario:
    rng = Random(SEED)
    streets = [road for road in road_map.roads if road.kind in STREET_KINDS]
    lengths = [road.kilometres for road in streets]
    places = [DEPOT]
    orders: list[Order] = []
    while len(orders) < ORDERS:
        [street] = rng.choices(streets, lengths)
        x, y = rng.choice(street.line)
        # Up to about 30 m from the middle of the street.
        location = Location(
            round(x + rng.uniform(-0.0003, 0.0003), 6), round(y + rng.uniform(-0.0003, 0.0003), 6)
        )
        if min(kilometres_between(location, place) for place in places) < MIN_SPACING_KILOMETRES:
            continue
        if road_map.nearest_junction(location)[1] > MAX_JUNCTION_KILOMETRES:
            continue
        places.append(location)
        [(start, end, _)] = rng.choices(WINDOWS, [weight for *_, weight in WINDOWS])
        orders.append(
            Order(
                id=f"D{len(orders) + 1:02}",
                location=location,
                demand=rng.randint(3, 15),
                window_start=start,
                window_end=end,
                service_duration=rng.randint(4, 10),
            )
        )
    return Scenario(
        id="central_delhi",
        name="Central Delhi deliveries",
        description=(
            f"{ORDERS} made-up orders on real streets around Connaught Place, for {VEHICLES} vans "
            "working 09:00 to 14:00."
        ),
        is_demonstration_data=True,
        coordinate_system=CoordinateSystem.GEOGRAPHIC,
        starts_at=time(9),
        depot=Depot("depot", DEPOT),
        vehicles=tuple(
            Vehicle(f"V{number}", CAPACITY, 0, SHIFT) for number in range(1, VEHICLES + 1)
        ),
        orders=tuple(orders),
    )


def main() -> None:
    scenario = build_scenario(load_road_map())
    path = SCENARIO_DIR / f"{scenario.id}.json"
    text = json.dumps(asdict(scenario), indent=2, default=str)
    path.write_text(text + "\n", encoding="utf-8", newline="\n")
    print(f"Saved {len(scenario.orders)} orders to {path}")


if __name__ == "__main__":
    main()
