import json
from collections.abc import Callable
from datetime import time
from math import inf, nan
from pathlib import Path
from typing import Any

import pytest

from app.domain.models import Location, Order
from app.scenarios import SCENARIO_DIR, InvalidScenarioError, load_scenario, load_scenarios

RawScenario = dict[str, Any]


@pytest.fixture
def raw() -> RawScenario:
    data: RawScenario = json.loads((SCENARIO_DIR / "tiny.json").read_text(encoding="utf-8"))
    return data


@pytest.fixture
def load(tmp_path: Path) -> Callable[[RawScenario], object]:
    def write_and_load(data: RawScenario) -> object:
        path = tmp_path / "scenario.json"
        path.write_text(json.dumps(data), encoding="utf-8")
        return load_scenario(path)

    return write_and_load


@pytest.mark.parametrize("path", sorted(SCENARIO_DIR.glob("*.json")), ids=lambda path: path.stem)
def test_bundled_scenarios_are_valid(path: Path) -> None:
    assert load_scenario(path).id == path.stem


def test_tiny_scenario_values() -> None:
    scenario = load_scenario(SCENARIO_DIR / "tiny.json")

    assert scenario.starts_at == time(8)
    assert [vehicle.id for vehicle in scenario.vehicles] == ["V1", "V2"]
    assert scenario.orders[2] == Order("C", Location(0, 8), 4, 20, 30, 2)


def test_decimal_times_are_preserved(raw: RawScenario, load: Callable[[RawScenario], Any]) -> None:
    raw["orders"][0]["window_end"] = 40.123456789
    assert load(raw).orders[0].window_end == 40.123456789


def test_zero_width_window_is_allowed(raw: RawScenario, load: Callable[[RawScenario], Any]) -> None:
    raw["orders"][0].update(window_start=10, window_end=10)
    assert load(raw).orders[0].window_start == 10


def test_order_too_large_for_the_fleet_is_not_an_input_error(
    raw: RawScenario, load: Callable[[RawScenario], Any]
) -> None:
    raw["orders"][0]["demand"] = 999
    assert load(raw).orders[0].demand == 999


@pytest.mark.parametrize(
    ("section", "changes", "message"),
    [
        ("orders", {"id": "B"}, "duplicate location id: B"),
        ("orders", {"id": "depot"}, "duplicate location id: depot"),
        ("orders", {"demand": 0}, "order A: demand must be positive"),
        ("orders", {"demand": nan}, "order A: values must be finite"),
        ("orders", {"service_duration": -1}, "service duration must not be negative"),
        ("orders", {"window_start": -1}, "must not open before the scenario starts"),
        ("orders", {"window_start": 41}, "must not close before it opens"),
        ("orders", {"location": {"x": inf, "y": 0}}, "order A: coordinates must be finite"),
        ("orders", {"demand": "4"}, "orders.0.demand"),
        ("orders", {"priority": 1}, "orders.0.priority"),
        ("vehicles", {"id": "V2"}, "duplicate vehicle id: V2"),
        ("vehicles", {"capacity": 0}, "vehicle V1: capacity must be positive"),
        ("vehicles", {"capacity": inf}, "vehicle V1: values must be finite"),
        ("vehicles", {"shift_start": -1}, "shift must not start before the scenario"),
        ("vehicles", {"shift_end": 0}, "shift must end after it starts"),
    ],
)
def test_malformed_records_are_rejected(
    raw: RawScenario,
    load: Callable[[RawScenario], Any],
    section: str,
    changes: dict[str, Any],
    message: str,
) -> None:
    raw[section][0].update(changes)
    with pytest.raises(InvalidScenarioError, match=message):
        load(raw)


@pytest.mark.parametrize("section", ["vehicles", "orders"])
def test_empty_sections_are_rejected(
    raw: RawScenario, load: Callable[[RawScenario], Any], section: str
) -> None:
    raw[section] = []
    with pytest.raises(InvalidScenarioError, match=f"{section} must not be empty"):
        load(raw)


def test_geographic_coordinates_must_be_in_range(
    raw: RawScenario, load: Callable[[RawScenario], Any]
) -> None:
    raw["coordinate_system"] = "geographic"
    raw["depot"]["location"] = {"x": 77.2, "y": 91}
    with pytest.raises(InvalidScenarioError, match="depot: longitude or latitude"):
        load(raw)


def test_all_problems_are_reported_together(
    raw: RawScenario, load: Callable[[RawScenario], Any]
) -> None:
    raw["orders"][0]["demand"] = -1
    raw["vehicles"][0]["capacity"] = -1
    with pytest.raises(InvalidScenarioError) as caught:
        load(raw)
    assert len(caught.value.problems) == 2


def test_invalid_json_is_rejected(tmp_path: Path) -> None:
    path = tmp_path / "broken.json"
    path.write_text("{", encoding="utf-8")
    with pytest.raises(InvalidScenarioError, match=r"broken\.json"):
        load_scenario(path)


def test_two_files_cannot_share_a_scenario_id(raw: RawScenario, tmp_path: Path) -> None:
    for name in ("first.json", "second.json"):
        (tmp_path / name).write_text(json.dumps(raw), encoding="utf-8")
    with pytest.raises(InvalidScenarioError, match=r"second\.json: duplicate scenario id: tiny"):
        load_scenarios(tmp_path)


@pytest.mark.parametrize("section", ["vehicles", "orders"])
def test_blank_ids_are_rejected(
    raw: RawScenario, load: Callable[[RawScenario], Any], section: str
) -> None:
    raw[section][0]["id"] = " "
    with pytest.raises(InvalidScenarioError, match="ids must not be blank"):
        load(raw)
