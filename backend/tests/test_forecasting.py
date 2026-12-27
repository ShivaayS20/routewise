from collections import defaultdict
from dataclasses import replace
from datetime import date
from pathlib import Path
from random import Random

import pytest

from app.domain.models import Location, Scenario
from app.forecasting.demand import (
    HISTORY_PATH,
    DemandHistory,
    DemandHistoryError,
    PastOrder,
    Zone,
    aggregate,
    customer_zones,
    load_past_orders,
    zone_of,
)
from app.forecasting.demo_history import build_history, write_history
from app.forecasting.moving_average import (
    CANDIDATES,
    MovingAverage,
    choose_method,
    forecast_days,
    forecast_next_day,
    score,
    score_overall,
    score_zones,
    split_days,
)
from app.forecasting.report import (
    REPORT_PATH,
    TEST_DAYS,
    VALIDATION_DAYS,
    load_demand_history,
    render_report,
)
from app.scenarios import SCENARIO_DIR, load_scenario

MONDAY = date(2026, 6, 29)
TUESDAY = date(2026, 6, 30)
THURSDAY = date(2026, 7, 2)


@pytest.fixture(scope="module")
def customers() -> Scenario:
    return load_scenario(SCENARIO_DIR / "central_delhi.json")


@pytest.fixture(scope="module")
def history() -> DemandHistory:
    return load_demand_history()


def one_zone(*daily: int) -> DemandHistory:
    return DemandHistory(MONDAY, {Zone.NORTH_EAST: daily})


def test_zones_are_the_four_areas_around_the_depot() -> None:
    depot = Location(77, 28)
    assert zone_of(Location(76, 29), depot) is Zone.NORTH_WEST
    assert zone_of(Location(78, 29), depot) is Zone.NORTH_EAST
    assert zone_of(Location(76, 27), depot) is Zone.SOUTH_WEST
    assert zone_of(Location(78, 27), depot) is Zone.SOUTH_EAST
    assert zone_of(depot, depot) is Zone.NORTH_EAST


def test_orders_are_added_up_by_zone_and_day_with_gaps_as_zero() -> None:
    zones = {"A": Zone.NORTH_WEST, "B": Zone.NORTH_WEST, "C": Zone.SOUTH_EAST}
    orders = [
        PastOrder(THURSDAY, "A", 7),
        PastOrder(MONDAY, "A", 2),
        PastOrder(MONDAY, "B", 3),
        PastOrder(TUESDAY, "C", 4),
    ]
    history = aggregate(orders, zones)
    assert (history.first_day, history.days, history.date_of(3)) == (MONDAY, 4, THURSDAY)
    assert history.demand == {
        Zone.NORTH_WEST: (5, 0, 0, 7),
        Zone.NORTH_EAST: (0, 0, 0, 0),
        Zone.SOUTH_WEST: (0, 0, 0, 0),
        Zone.SOUTH_EAST: (0, 4, 0, 0),
    }


@pytest.mark.parametrize(
    ("orders", "message"),
    [
        ([], "no orders"),
        ([PastOrder(MONDAY, "Z", 1)], "unknown customer Z"),
        ([PastOrder(MONDAY, "A", 0)], "must be positive"),
    ],
)
def test_bad_histories_are_rejected(orders: list[PastOrder], message: str) -> None:
    with pytest.raises(DemandHistoryError, match=message):
        aggregate(orders, {"A": Zone.NORTH_WEST})


@pytest.mark.parametrize("row", ["2026-13-01,A,1", "2026-06-29,A,many", "2026-06-29,A"])
def test_unreadable_rows_name_their_line(tmp_path: Path, row: str) -> None:
    path = tmp_path / "history.csv"
    path.write_text(f"date,customer_id,demand\n2026-06-29,A,1\n{row}\n", encoding="utf-8")
    with pytest.raises(DemandHistoryError, match=r"history\.csv line 3"):
        load_past_orders(path)


def test_moving_averages_by_hand() -> None:
    past = list(range(1, 15))
    assert MovingAverage(3).next_day(past) == 13
    # Two weeks back from day 15 are days 8 and 1.
    assert MovingAverage(2, step=7).next_day(past) == 4.5
    with pytest.raises(ValueError, match="needs 21 past days, not 14"):
        MovingAverage(3, step=7).next_day(past)


def test_scores_by_hand() -> None:
    result = score([10, 0, 30], [12, 1, 24])
    assert (result.mae, result.wape, result.bias) == (3, 9 / 40, -3 / 40)
    for actual, forecast in (([], []), ([1], [1, 2]), ([0, 0], [1, 1])):
        with pytest.raises(ValueError, match=r"same number|undefined"):
            score(actual, forecast)


def test_split_is_in_date_order_without_overlap() -> None:
    split = split_days(10, validation=3, test=2)
    assert [*split.starting, *split.validation, *split.test] == list(range(10))
    assert (len(split.validation), len(split.test)) == (3, 2)
    with pytest.raises(ValueError, match="too few"):
        split_days(5, validation=3, test=2)


@pytest.mark.parametrize("method", CANDIDATES, ids=lambda method: method.name)
def test_forecasts_never_use_the_day_itself_or_later(
    history: DemandHistory, method: MovingAverage
) -> None:
    rng = Random(1)
    for day in (method.days_needed, 100, history.days - 1):
        future_changed = replace(
            history,
            demand={
                zone: (*daily[:day], *(rng.randint(0, 9999) for _ in daily[day:]))
                for zone, daily in history.demand.items()
            },
        )
        assert forecast_days(method, future_changed, [day]) == forecast_days(method, history, [day])


def test_test_days_do_not_affect_the_choice() -> None:
    # Weekly demand until the test days, where only the latest days would forecast well.
    weekly = [10, 20, 30, 40, 50, 60, 70] * 4
    history = one_zone(*weekly, *([500] * 7))
    split = split_days(history.days, validation=7, test=7)
    candidates = (MovingAverage(1), MovingAverage(1, step=7))
    chosen = choose_method(history, split.validation, candidates)
    assert chosen == candidates[1]
    assert (
        score_overall(candidates[0], history, split.test).wape
        < score_overall(chosen, history, split.test).wape
    )


def test_next_day_forecast_uses_the_whole_history() -> None:
    assert forecast_next_day(MovingAverage(2), one_zone(1, 2, 4)) == {Zone.NORTH_EAST: 3}


def test_bundled_history_and_report_are_reproducible(
    customers: Scenario, history: DemandHistory, tmp_path: Path
) -> None:
    copy = tmp_path / "history.csv"
    write_history(build_history(customers), copy)
    assert copy.read_bytes() == HISTORY_PATH.read_bytes()
    report = render_report(history)
    assert report == REPORT_PATH.read_text(encoding="utf-8")
    assert "The demand history is invented" in report


def test_test_scores_match_a_separate_calculation(
    customers: Scenario, history: DemandHistory
) -> None:
    zones = customer_zones(customers)
    totals: defaultdict[tuple[Zone, int], int] = defaultdict(int)
    for line in HISTORY_PATH.read_text(encoding="utf-8").splitlines()[1:]:
        day, customer, amount = line.split(",")
        totals[zones[customer], date.fromisoformat(day).toordinal()] += int(amount)
    last = max(day for _, day in totals)

    split = split_days(history.days, VALIDATION_DAYS, TEST_DAYS)
    chosen = choose_method(history, split.validation)
    assert chosen == MovingAverage(8, step=7)
    errors = {
        zone: [
            abs(sum(totals[zone, day - 7 * week] for week in range(1, 9)) / 8 - totals[zone, day])
            for day in range(last - 27, last + 1)
        ]
        for zone in Zone
    }
    for zone, result in score_zones(chosen, history, split.test).items():
        assert result.mae == pytest.approx(sum(errors[zone]) / 28)
    demand = sum(totals[zone, day] for zone in Zone for day in range(last - 27, last + 1))
    overall = score_overall(chosen, history, split.test)
    assert overall.wape == pytest.approx(sum(map(sum, errors.values())) / demand)
