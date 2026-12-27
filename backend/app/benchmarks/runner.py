"""Run every planning method on the bundled Solomon instances and save the raw results.

Usage, from `backend`: python -m app.benchmarks.runner [INSTANCE ...]
"""

import platform
import sys
from collections.abc import Iterable, Iterator
from dataclasses import dataclass, replace
from hashlib import sha256
from pathlib import Path
from statistics import median

from pydantic import TypeAdapter

from app.benchmarks.solomon import load_solomon
from app.domain.models import ObjectiveMode, PlanStatus
from app.domain.objective import Objective
from app.optimization.alns import SearchSettings
from app.planner import DEFAULT_SEARCH, Algorithm, SolverStep, run_planner
from app.routing.costs import PlanarCosts

BENCHMARK_DIR = Path(__file__).resolve().parents[2] / "data" / "benchmarks"
INSTANCE_DIR = BENCHMARK_DIR / "solomon"
RESULTS_PATH = BENCHMARK_DIR / "results" / "solomon.json"

OBJECTIVE_MODE = ObjectiveMode.VEHICLES_THEN_DISTANCE
# Methods without chance always give the same plan, so repeating them only steadies the runtimes.
REPETITIONS = 3
# The adaptive search runs once with each seed. The first is the one the application uses.
SEEDS = (DEFAULT_SEARCH.seed, DEFAULT_SEARCH.seed + 1, DEFAULT_SEARCH.seed + 2)


@dataclass(frozen=True, slots=True)
class BenchmarkRun:
    """One validated result. `routes` lists customer numbers in visiting order.

    `runtime_seconds` is the median of `repeated_runtimes_seconds`. `search` holds the seed and
    settings of the adaptive search.
    """

    instance: str
    instance_sha256: str
    customers: int
    algorithm: Algorithm
    search: SearchSettings | None
    status: PlanStatus
    objective: Objective
    runtime_seconds: float
    repeated_runtimes_seconds: tuple[float, ...]
    steps: tuple[SolverStep, ...]
    routes: tuple[tuple[str, ...], ...]


@dataclass(frozen=True, slots=True)
class BenchmarkReport:
    """`distances` states how travel is measured, which decides what results are comparable."""

    objective_mode: ObjectiveMode
    distances: str
    python: str
    machine: str
    processor: str
    runs: tuple[BenchmarkRun, ...]


def run_benchmarks(paths: Iterable[Path]) -> Iterator[BenchmarkRun]:
    """Run one method at a time, so that runs do not slow each other down."""
    for path in paths:
        scenario = load_solomon(path)
        costs = PlanarCosts(scenario)
        for algorithm, search, repetitions in _schedule():
            repeats = [
                run_planner(scenario, costs, algorithm, OBJECTIVE_MODE, search)
                for _ in range(repetitions)
            ]
            run = repeats[0]
            if any(repeat.plan != run.plan for repeat in repeats):
                raise RuntimeError(f"{algorithm} gave different plans for {path.stem}")
            runtimes = tuple(repeat.runtime_seconds for repeat in repeats)
            yield BenchmarkRun(
                instance=path.stem.upper(),
                instance_sha256=sha256(path.read_bytes()).hexdigest(),
                customers=len(scenario.orders),
                algorithm=algorithm,
                search=run.search,
                status=run.plan.status,
                objective=run.objective,
                runtime_seconds=median(runtimes),
                repeated_runtimes_seconds=runtimes,
                steps=run.steps,
                routes=tuple(
                    tuple(stop.order_id for stop in route.stops) for route in run.plan.routes
                ),
            )


def _schedule() -> Iterator[tuple[Algorithm, SearchSettings, int]]:
    """Yield each method with its settings and number of repetitions."""
    for algorithm in Algorithm:
        if algorithm is Algorithm.ADAPTIVE_SEARCH:
            for seed in SEEDS:
                yield algorithm, replace(DEFAULT_SEARCH, seed=seed), 1
        else:
            yield algorithm, DEFAULT_SEARCH, REPETITIONS


def write_report(runs: Iterable[BenchmarkRun], path: Path) -> None:
    report = BenchmarkReport(
        objective_mode=OBJECTIVE_MODE,
        distances="Euclidean, double precision, not rounded",
        python=platform.python_version(),
        machine=f"{platform.system()} {platform.machine()}",
        processor=platform.processor(),
        runs=tuple(runs),
    )
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(TypeAdapter(BenchmarkReport).dump_json(report, indent=1) + b"\n")


def main(names: list[str]) -> None:
    available = {path.stem.upper(): path for path in sorted(INSTANCE_DIR.glob("*.txt"))}
    chosen = [name.upper() for name in names] or list(available)
    if unknown := [name for name in chosen if name not in available]:
        sys.exit(f"Unknown instances: {', '.join(unknown)}. Available: {', '.join(available)}")
    if not chosen:
        sys.exit(f"No instances found in {INSTANCE_DIR}")

    runs: list[BenchmarkRun] = []
    print(f"{'instance':10}{'method':28}{'served':>8}{'vehicles':>10}{'distance':>11}{'time':>9}")
    for run in run_benchmarks(available[name] for name in chosen):
        runs.append(run)
        result = run.objective
        print(
            f"{run.instance:10}{run.algorithm:28}{result.served_orders:>8}"
            f"{result.vehicles_used:>10}{result.distance:>11.2f}{run.runtime_seconds:>8.2f}s",
            flush=True,
        )
    # A partial run must not replace the complete results.
    if names:
        print("Results are saved only when every instance is run.")
    else:
        write_report(runs, RESULTS_PATH)
        print(f"Saved {RESULTS_PATH}")


if __name__ == "__main__":
    main(sys.argv[1:])
