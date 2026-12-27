import json
from hashlib import sha256
from itertools import chain, product
from pathlib import Path

import pytest

from app.benchmarks import runner
from app.benchmarks.solomon import load_solomon, parse_solomon
from app.domain.models import Location, Order, PlanStatus
from app.optimization.evaluation import Problem
from app.planner import Algorithm
from app.routing.costs import PlanarCosts
from app.scenarios import InvalidScenarioError

# Invented numbers in the benchmark's layout, not a real instance.
SMALL = """\
T1

VEHICLE
NUMBER     CAPACITY
  3         10

CUSTOMER
CUST NO.  XCOORD.   YCOORD.    DEMAND   READY TIME  DUE DATE   SERVICE   TIME

    0      0         0          0          0        100          0
    1      3         4          6          0         50.25      10
    2      6.5       8          4         20         90         10
    3     -3         4          5          0         60         10
"""


def test_reads_every_field_without_rounding() -> None:
    scenario = parse_solomon(SMALL, "t1.txt")
    assert scenario.id == "t1"
    assert scenario.depot.location == Location(0, 0)
    assert [vehicle.id for vehicle in scenario.vehicles] == ["V1", "V2", "V3"]
    assert {(v.capacity, v.shift_start, v.shift_end) for v in scenario.vehicles} == {(10, 0, 100)}
    assert scenario.orders[0] == Order("1", Location(3, 4), 6, 0, 50.25, 10)
    assert scenario.orders[1].location.x == 6.5
    assert len(scenario.orders) == 3
    assert not scenario.is_demonstration_data


def test_layout_differences_between_copies_are_accepted() -> None:
    compact = "\r\n".join(" ".join(line.split()) for line in SMALL.splitlines() if line.strip())
    assert parse_solomon(compact, "t1.txt") == parse_solomon(SMALL, "t1.txt")


@pytest.mark.parametrize(
    ("old", "new", "message"),
    [
        ("VEHICLE\n", "", "not a Solomon file"),
        ("DUE DATE", "CLOSES", "line 8: unexpected customer columns"),
        ("    2      6.5       8 ", "    2      6.5 ", "line 12: expected 7 values, found 6"),
        ("50.25", "late", "line 11: every value must be a number"),
        ("50.25", "nan", "line 11: values must be finite"),
        ("  3         10\n", "  2.5       10\n", "positive whole number"),
        ("  3         10\n", "  0         10\n", "positive whole number"),
        ("    2      6.5", "    1      6.5", "customers must be numbered"),
        ("    0      0         0          0 ", "    0      0         0          1 ", "no demand"),
        ("50.25", "-5", "order 1: time window must not close before it opens"),
        (
            "    1      3         4          6",
            "    1      3         4          0",
            "demand must be",
        ),
    ],
)
def test_malformed_files_are_rejected_with_a_reason(old: str, new: str, message: str) -> None:
    assert old in SMALL
    with pytest.raises(InvalidScenarioError, match=message):
        parse_solomon(SMALL.replace(old, new, 1), "t1.txt")


def test_truncated_files_are_rejected() -> None:
    for line_count in range(9):
        with pytest.raises(InvalidScenarioError):
            parse_solomon("\n".join(SMALL.splitlines()[:line_count]), "t1.txt")


@pytest.fixture
def small_benchmark(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    (tmp_path / "t1.txt").write_text(SMALL, encoding="ascii")
    monkeypatch.setattr(runner, "INSTANCE_DIR", tmp_path)
    monkeypatch.setattr(runner, "RESULTS_PATH", tmp_path / "results" / "solomon.json")
    return tmp_path


def test_runner_saves_structured_repeatable_results(small_benchmark: Path) -> None:
    def results() -> dict[str, object]:
        runner.main([])
        report = json.loads(runner.RESULTS_PATH.read_bytes())
        for run in report["runs"]:
            assert run.pop("runtime_seconds") in run.pop("repeated_runtimes_seconds")
            for step in run["steps"]:
                assert step.pop("runtime_seconds") >= 0
        methods = list(dict.fromkeys(run["algorithm"] for run in report["runs"]))
        assert methods == list(Algorithm)
        seeds = [run["search"]["seed"] for run in report["runs"] if run["search"]]
        assert seeds == list(runner.SEEDS)
        for run in report["runs"]:
            assert run["status"] == PlanStatus.FEASIBLE
            assert sorted(chain.from_iterable(run["routes"])) == ["1", "2", "3"]
            assert run["objective"]["vehicles_used"] == len(run["routes"])
        return dict(report)

    assert results() == results()


def test_partial_run_does_not_replace_saved_results(small_benchmark: Path) -> None:
    runner.main(["t1"])
    assert not runner.RESULTS_PATH.exists()


def test_unknown_instance_is_reported(small_benchmark: Path) -> None:
    with pytest.raises(SystemExit, match=r"Unknown instances: X9\. Available: T1"):
        runner.main(["x9"])


@pytest.mark.parametrize("path", sorted(runner.INSTANCE_DIR.glob("*.txt")), ids=lambda p: p.stem)
def test_bundled_instances_have_the_published_dimensions(path: Path) -> None:
    scenario = load_solomon(path)
    assert scenario.id == path.stem.lower()
    assert (len(scenario.vehicles), len(scenario.orders)) == (25, 100)


def test_saved_results_can_be_rebuilt_from_the_bundled_files() -> None:
    results_path = runner.BENCHMARK_DIR / "results" / "solomon.json"
    runs = json.loads(results_path.read_bytes())["runs"]
    paths = {path.stem: path for path in runner.INSTANCE_DIR.glob("*.txt")}
    assert {(run["instance"], run["algorithm"]) for run in runs} == set(product(paths, Algorithm))
    for run in runs:
        path = paths[run["instance"]]
        assert run["instance_sha256"] == sha256(path.read_bytes()).hexdigest()
        scenario = load_solomon(path)
        problem = Problem(scenario, PlanarCosts(scenario), runner.OBJECTIVE_MODE)
        orders = {order.id: order for order in scenario.orders}
        routes = [
            problem.build(scenario.vehicles[0], [orders[order_id] for order_id in route])
            for route in run["routes"]
        ]
        distance = sum(route.distance for route in routes if route)
        assert all(routes)
        assert distance == pytest.approx(run["objective"]["distance"])
