"""Moving-average forecasts, chosen and scored in date order."""

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass

from app.forecasting.demand import DemandHistory, Zone


@dataclass(frozen=True, slots=True)
class MovingAverage:
    """The mean of `count` past days, `step` days apart.

    A step of 1 averages the latest days. A step of 7 averages the same weekday in recent weeks.
    """

    count: int
    step: int = 1

    @property
    def name(self) -> str:
        if self.step == 7:
            return f"Same weekday, last {self.count} weeks"
        return f"Last {self.count} days"

    @property
    def days_needed(self) -> int:
        return self.count * self.step

    def next_day(self, past: Sequence[float]) -> float:
        """Forecast the day after `past`, which is all that this method ever sees."""
        if len(past) < self.days_needed:
            raise ValueError(f"{self.name} needs {self.days_needed} past days, not {len(past)}")
        return sum(past[-self.step * back] for back in range(1, self.count + 1)) / self.count


CANDIDATES = (
    MovingAverage(7),
    MovingAverage(14),
    MovingAverage(28),
    MovingAverage(2, step=7),
    MovingAverage(4, step=7),
    MovingAverage(8, step=7),
)

VALIDATION_DAYS = 28
TEST_DAYS = 28


@dataclass(frozen=True, slots=True)
class Split:
    """Day ranges in date order: `starting` days are only ever used as past demand."""

    starting: range
    validation: range
    test: range


@dataclass(frozen=True, slots=True)
class Score:
    """`mae` is in demand units for one zone and day. `wape` and `bias` are shares of demand.

    A positive bias means the forecasts were too high in total.
    """

    mae: float
    wape: float
    bias: float


def split_days(days: int, validation: int, test: int) -> Split:
    """Keep the latest days for testing and the ones just before for validation."""
    starting = days - validation - test
    if min(starting, validation, test) <= 0:
        raise ValueError(f"{days} days are too few to split")
    return Split(range(starting), range(starting, starting + validation), range(days - test, days))


def forecast_days(
    method: MovingAverage, history: DemandHistory, days: Iterable[int]
) -> dict[Zone, list[float]]:
    """Forecast each day from the days before it, as if standing at the end of the previous day."""
    days = list(days)
    return {
        zone: [method.next_day(daily[:day]) for day in days]
        for zone, daily in history.demand.items()
    }


def score(actual: Sequence[float], forecast: Sequence[float]) -> Score:
    if not actual or len(actual) != len(forecast):
        raise ValueError("a score needs the same number of actual and forecast values")
    total = sum(actual)
    if total <= 0:
        raise ValueError("WAPE is undefined when there was no demand at all")
    errors = [guess - real for real, guess in zip(actual, forecast, strict=True)]
    missed = sum(map(abs, errors))
    return Score(mae=missed / len(actual), wape=missed / total, bias=sum(errors) / total)


def score_zones(method: MovingAverage, history: DemandHistory, days: range) -> dict[Zone, Score]:
    forecasts = forecast_days(method, history, days)
    return {zone: score(_on(history, zone, days), forecasts[zone]) for zone in history.demand}


def score_overall(method: MovingAverage, history: DemandHistory, days: range) -> Score:
    """Score every zone and day together."""
    forecasts = forecast_days(method, history, days)
    actual = [value for zone in history.demand for value in _on(history, zone, days)]
    return score(actual, [value for zone in history.demand for value in forecasts[zone]])


def choose_method(
    history: DemandHistory, validation: range, candidates: Sequence[MovingAverage] = CANDIDATES
) -> MovingAverage:
    """Return the lowest validation WAPE. Test days play no part, and ties keep the earlier one."""
    return min(candidates, key=lambda method: score_overall(method, history, validation).wape)


def forecast_next_day(method: MovingAverage, history: DemandHistory) -> Mapping[Zone, float]:
    """Forecast the first day after the history ends."""
    return {zone: method.next_day(daily) for zone, daily in history.demand.items()}


def _on(history: DemandHistory, zone: Zone, days: range) -> tuple[int, ...]:
    return history.demand[zone][days.start : days.stop]
