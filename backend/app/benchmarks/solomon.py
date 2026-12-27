"""Reader for Solomon's text format for vehicle routing problems with time windows."""

from math import isfinite
from pathlib import Path

from app.domain.models import CoordinateSystem, Depot, Location, Order, Scenario, Vehicle
from app.domain.validation import scenario_problems
from app.scenarios import InvalidScenarioError

_VEHICLE_HEADER = "NUMBER CAPACITY"
_CUSTOMER_HEADER = "CUST NO. XCOORD. YCOORD. DEMAND READY TIME DUE DATE SERVICE TIME"

Row = list[float]


def load_solomon(path: Path) -> Scenario:
    return parse_solomon(path.read_text(encoding="ascii"), path.name)


def parse_solomon(text: str, source: str) -> Scenario:
    """Read an instance, keeping its numbers and time units exactly as given.

    Customer 0 is the depot, and its time window becomes every vehicle's shift.
    """
    # Blank lines and column spacing vary between copies of the files.
    lines = [
        (number, " ".join(line.split()))
        for number, line in enumerate(text.splitlines(), start=1)
        if line.strip()
    ]
    headers = [line.upper() for _, line in lines[1:5]]
    if len(lines) < 7 or [headers[0], headers[1], headers[3]] != [
        "VEHICLE",
        _VEHICLE_HEADER,
        "CUSTOMER",
    ]:
        raise InvalidScenarioError(source, ["not a Solomon file, or incomplete"])
    if lines[5][1].upper() != _CUSTOMER_HEADER:
        raise InvalidScenarioError(source, [f"line {lines[5][0]}: unexpected customer columns"])

    problems: list[str] = []
    fleet = _read_row(lines[3], 2, problems)
    rows = [_read_row(line, 7, problems) for line in lines[6:]]
    if problems or not fleet:
        raise InvalidScenarioError(source, problems)
    customers = [row for row in rows if row]
    problems += _layout_problems(fleet, customers)
    if problems:
        raise InvalidScenarioError(source, problems)

    scenario = _to_scenario(lines[0][1], fleet, customers)
    if problems := scenario_problems(scenario):
        raise InvalidScenarioError(source, problems)
    return scenario


def _read_row(line: tuple[int, str], width: int, problems: list[str]) -> Row | None:
    number, text = line
    try:
        values = [float(value) for value in text.split()]
    except ValueError:
        problems.append(f"line {number}: every value must be a number")
        return None
    if len(values) != width:
        problems.append(f"line {number}: expected {width} values, found {len(values)}")
        return None
    if not all(map(isfinite, values)):
        problems.append(f"line {number}: values must be finite")
        return None
    return values


def _layout_problems(fleet: Row, customers: list[Row]) -> list[str]:
    problems: list[str] = []
    if fleet[0] < 1 or not fleet[0].is_integer():
        problems.append("number of vehicles must be a positive whole number")
    if [row[0] for row in customers] != list(range(len(customers))):
        problems.append("customers must be numbered 0, 1, 2 and so on, starting with the depot")
    _, _, _, demand, _, _, service = customers[0]
    if demand or service:
        problems.append("the depot must have no demand and no service time")
    return problems


def _to_scenario(name: str, fleet: Row, customers: list[Row]) -> Scenario:
    vehicle_count, capacity = int(fleet[0]), fleet[1]
    _, depot_x, depot_y, _, opens, closes, _ = customers[0]
    return Scenario(
        id=name.lower(),
        name=f"Solomon {name}",
        description=f"Public benchmark instance with {len(customers) - 1} customers.",
        is_demonstration_data=False,
        coordinate_system=CoordinateSystem.PLANAR,
        starts_at=None,
        depot=Depot("depot", Location(depot_x, depot_y)),
        vehicles=tuple(
            Vehicle(f"V{index}", capacity, opens, closes) for index in range(1, vehicle_count + 1)
        ),
        orders=tuple(
            Order(f"{number:.0f}", Location(x, y), demand, ready, due, service)
            for number, x, y, demand, ready, due, service in customers[1:]
        ),
    )
