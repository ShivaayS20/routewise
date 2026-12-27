from itertools import product
from math import inf, nan
from random import Random

import pytest

from app.domain.models import (
    ObjectiveMode,
    PlanStatus,
    Scenario,
    UnservedOrder,
    UnservedReason,
)
from app.planner import Algorithm, run_planner
from app.routing.costs import Travel
from app.routing.road_network import Road, RoadCosts, RoadNetwork
from tests.helpers import with_order

PLACES = {"depot": "n0", "A": "n1", "B": "n2", "C": "n3"}


def two_way(origin: str, destination: str, distance: float, duration: float) -> list[Road]:
    return [
        Road(origin, destination, distance, duration),
        Road(destination, origin, distance, duration),
    ]


# A block with a slow direct street n0-n2 and a one-way street from n3 to n0.
BLOCK = [
    *two_way("n0", "n1", 6, 3),
    *two_way("n1", "n2", 8, 4),
    *two_way("n0", "n2", 10, 20),
    *two_way("n2", "n3", 6, 3),
    Road("n3", "n0", 8, 4),
]


def test_fastest_path_may_be_longer_than_the_direct_street() -> None:
    costs = RoadCosts(RoadNetwork(BLOCK), PLACES)
    assert costs.between("depot", "B") == Travel(distance=14, duration=7)


def test_one_way_streets_make_travel_asymmetric() -> None:
    costs = RoadCosts(RoadNetwork(BLOCK), PLACES)
    assert costs.between("C", "depot") == Travel(distance=8, duration=4)
    assert costs.between("depot", "C") == Travel(distance=20, duration=10)


def test_equal_durations_prefer_the_shorter_distance() -> None:
    network = RoadNetwork(
        [Road("a", "b", 9, 5), Road("a", "b", 7, 5), Road("a", "c", 1, 2), Road("c", "b", 1, 3)]
    )
    assert network.fastest_paths("a", ["b"]).travel == {"b": Travel(distance=2, duration=5)}


def test_places_can_share_a_node() -> None:
    costs = RoadCosts(RoadNetwork(BLOCK), {"depot": "n0", "A": "n1", "B": "n1"})
    assert costs.between("A", "B") == Travel(distance=0, duration=0)
    assert costs.between("depot", "A") == costs.between("depot", "B")


def test_missing_path_is_reported_in_the_blocked_direction_only() -> None:
    network = RoadNetwork([*BLOCK, Road("n1", "island", 1, 1)])
    costs = RoadCosts(network, {"depot": "n0", "A": "island"})
    assert costs.between("depot", "A") == Travel(distance=7, duration=4)
    assert costs.between("A", "depot") is None


def test_place_outside_the_network_is_rejected() -> None:
    with pytest.raises(ValueError, match="A is placed at n9, which is not in the road network"):
        RoadCosts(RoadNetwork(BLOCK), {"depot": "n0", "A": "n9"})


@pytest.mark.parametrize("cost", [-1, nan, inf])
def test_impossible_road_costs_are_rejected(cost: float) -> None:
    for road in (Road("a", "b", cost, 1), Road("a", "b", 1, cost)):
        with pytest.raises(ValueError, match="road a to b"):
            RoadNetwork([road])


@pytest.mark.parametrize("seed", range(30))
def test_matches_floyd_warshall_on_random_networks(seed: int) -> None:
    rng = Random(seed)
    nodes = [f"n{index}" for index in range(12)]
    # Whole-number costs avoid rounding differences and make equal durations common.
    roads = []
    for _ in range(rng.randint(12, 40)):
        origin, destination = rng.sample(nodes, 2)
        roads.append(Road(origin, destination, rng.randint(0, 9), rng.randint(0, 9)))
    best = {(a, b): (0.0, 0.0) if a == b else (inf, inf) for a, b in product(nodes, nodes)}
    for road in roads:
        pair = (road.origin, road.destination)
        best[pair] = min(best[pair], (road.duration, road.distance))
    for middle, start, end in product(nodes, repeat=3):
        first, second = best[start, middle], best[middle, end]
        best[start, end] = min(best[start, end], (first[0] + second[0], first[1] + second[1]))

    network = RoadNetwork(roads)
    present = [node for node in nodes if node in network]
    costs = RoadCosts(network, {node: node for node in present})
    for start, end in product(present, repeat=2):
        duration, distance = best[start, end]
        expected = None if duration == inf else Travel(distance, duration)
        assert costs.between(start, end) == expected


def test_planner_uses_road_costs(tiny: Scenario) -> None:
    costs = RoadCosts(RoadNetwork(BLOCK), PLACES)
    run = run_planner(tiny, costs, Algorithm.NEAREST_FEASIBLE, ObjectiveMode.OPERATIONAL_DISTANCE)
    [first, second] = run.plan.routes
    assert [stop.order_id for stop in first.stops] == ["A", "B"]
    assert [stop.arrival for stop in first.stops] == [3, 9]
    assert (first.distance, first.depot_return) == (28, 18)
    assert [stop.order_id for stop in second.stops] == ["C"]
    assert (second.distance, second.depot_return) == (28, 26)


def test_order_with_no_way_back_is_unserved(tiny: Scenario) -> None:
    network = RoadNetwork([*BLOCK, Road("n1", "island", 1, 1)])
    costs = RoadCosts(network, {**PLACES, "C": "island"})
    scenario = with_order(tiny, "C", window_start=0)
    run = run_planner(
        scenario, costs, Algorithm.NEAREST_FEASIBLE, ObjectiveMode.OPERATIONAL_DISTANCE
    )
    assert run.plan.status is PlanStatus.FEASIBLE
    assert run.plan.unserved == (UnservedOrder("C", UnservedReason.UNREACHABLE),)
