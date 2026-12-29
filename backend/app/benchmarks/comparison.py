"""Run OR-Tools on the bundled Solomon instances and compare it with RouteWise's saved results.

Usage, from `backend`: python -m app.benchmarks.comparison [--report-only]
"""

import platform
import sys
from collections import Counter
from collections.abc import Iterator
from dataclasses import dataclass
from enum import StrEnum
from hashlib import sha256
from pathlib import Path

from pydantic import TypeAdapter

from app.benchmarks.runner import (
    BENCHMARK_DIR,
    INSTANCE_DIR,
    OBJECTIVE_MODE,
    RESULTS_PATH,
    BenchmarkReport,
    BenchmarkRun,
)
from app.benchmarks.solomon import load_solomon
from app.domain.models import ObjectiveMode, PlanStatus
from app.domain.objective import Objective
from app.planner import DEFAULT_SEARCH, Algorithm
from app.routing.costs import PlanarCosts

OR_TOOLS_PATH = BENCHMARK_DIR / "results" / "or_tools.json"
REPORT_PATH = BENCHMARK_DIR / "results" / "comparison.md"

COMPARED_ALGORITHM = Algorithm.ADAPTIVE_SEARCH
# The longest gives OR-Tools at least as much time as RouteWise's slowest search took.
TIME_LIMITS_SECONDS = (2, 10, 30)


@dataclass(frozen=True, slots=True)
class OrToolsRun:
    instance: str
    instance_sha256: str
    time_limit_seconds: int
    solver_status: str
    status: PlanStatus
    objective: Objective
    vehicle_cost: int
    runtime_seconds: float
    routes: tuple[tuple[str, ...], ...]


@dataclass(frozen=True, slots=True)
class OrToolsReport:
    """`vehicle_cost` in each run is in scaled units and only steers OR-Tools' search."""

    objective_mode: ObjectiveMode
    solver_version: str
    scale: int
    rounding: str
    first_solution: str
    metaheuristic: str
    seed: None
    python: str
    machine: str
    processor: str
    runs: tuple[OrToolsRun, ...]


def run_or_tools(paths: list[Path], time_limits: tuple[int, ...]) -> Iterator[OrToolsRun]:
    # OR-Tools is a development tool, and reading saved results must work without it.
    from app.benchmarks import or_tools

    for path in paths:
        scenario = load_solomon(path)
        for limit in time_limits:
            run = or_tools.solve_with_or_tools(scenario, PlanarCosts(scenario), limit)
            yield OrToolsRun(
                instance=path.stem.upper(),
                instance_sha256=sha256(path.read_bytes()).hexdigest(),
                time_limit_seconds=limit,
                solver_status=run.solver_status,
                status=run.plan.status,
                objective=run.objective,
                vehicle_cost=run.vehicle_cost,
                runtime_seconds=run.runtime_seconds,
                routes=tuple(
                    tuple(stop.order_id for stop in route.stops) for route in run.plan.routes
                ),
            )


def render_comparison(routewise: BenchmarkReport, reference: OrToolsReport) -> str:
    """Write the comparison as Markdown, using nothing but the saved results."""
    ours = {
        run.instance: run
        for run in routewise.runs
        if run.algorithm is COMPARED_ALGORITHM and run.search == DEFAULT_SEARCH
    }
    limits = sorted({run.time_limit_seconds for run in reference.runs})
    theirs = {(run.instance, run.time_limit_seconds): run for run in reference.runs}
    for other in reference.runs:
        our = ours.get(other.instance)
        if our is None or our.instance_sha256 != other.instance_sha256:
            raise ValueError(f"{other.instance}: the two result files use different instance files")

    lines = [
        "# RouteWise and OR-Tools on Solomon instances",
        "",
        "Generated from `solomon.json` and `or_tools.json` by `app.benchmarks.comparison`.",
        "",
        "Each cell shows vehicles, then distance. RouteWise is the adaptive search with "
        f"seed {DEFAULT_SEARCH.seed}.",
        "",
        "| Instance | RouteWise | Time |" + "".join(f" OR-Tools, {n} s |" for n in limits),
        "| --- | --- | --- |" + " --- |" * len(limits),
    ]
    for instance, run in ours.items():
        cells = [_result(theirs[instance, limit]) for limit in limits]
        lines.append(
            f"| {instance} | {_result(run)} | {run.runtime_seconds:.2f} s | "
            + " | ".join(cells)
            + " |"
        )
    lines += ["", "## Summary", ""]
    lines += [_summary(ours, theirs, limit) for limit in limits]
    lines += [
        "",
        "Results are compared by customers served, then vehicles, then distance to two decimals.",
        "",
        "## What is the same",
        "",
        "- Instance files, checked by SHA-256.",
        "- Capacity, time windows, service times, depot hours and number of vehicles.",
        "- Goal: serve everyone, then use the fewest vehicles, then drive the shortest distance.",
        "- Every plan is rebuilt and validated from the original, unrounded values.",
        "",
        "## What is different",
        "",
        f"- **Whole numbers.** OR-Tools only accepts integers, so values are multiplied by "
        f"{reference.scale:,}. {reference.rounding} It may therefore miss a route that only just "
        "fits.",
        "- **Vehicles first.** OR-Tools minimises one number, so each used vehicle costs more than "
        "any possible total distance. That cost is only used inside its search.",
        "- **Stopping.** RouteWise stops after a fixed number of rounds, so its results repeat "
        "exactly. OR-Tools always searches until its time limit, so its results can vary between "
        "runs and machines.",
        "- **Time.** The two were not given equal time. RouteWise's own time is in the table.",
        "- **Language.** RouteWise is written in Python and OR-Tools' search in C++, so the times "
        "compare the programs, not the algorithms.",
        "",
        "Neither solver proves that its plans are the best possible. These instances are a subset, "
        "so the results do not describe the whole benchmark.",
        "",
        "## Configuration",
        "",
        f"- OR-Tools {reference.solver_version}, first solution `{reference.first_solution}`, "
        f"search `{reference.metaheuristic}`. This search has no random seed setting.",
        f"- OR-Tools runs: Python {reference.python}, {reference.machine}, {reference.processor}.",
        f"- RouteWise runs: Python {routewise.python}, {routewise.machine}, {routewise.processor}.",
        "",
    ]
    return "\n".join(lines)


def _result(run: BenchmarkRun | OrToolsRun) -> str:
    if run.status is PlanStatus.NO_FEASIBLE_SOLUTION:
        return "no full plan"
    return f"{run.objective.vehicles_used} / {run.objective.distance:.2f}"


class Outcome(StrEnum):
    BETTER = "better"
    EQUAL = "equal"
    WORSE = "worse"


def compare_objectives(ours: Objective, theirs: Objective) -> Outcome:
    """Compare customers served, then vehicles, then distance to two decimals."""

    def key(objective: Objective) -> tuple[float, ...]:
        *counts, distance = objective.key(OBJECTIVE_MODE)
        return (*counts, round(distance, 2))

    if key(ours) == key(theirs):
        return Outcome.EQUAL
    return Outcome.BETTER if key(ours) < key(theirs) else Outcome.WORSE


def _summary(
    ours: dict[str, BenchmarkRun], theirs: dict[tuple[str, int], OrToolsRun], limit: int
) -> str:
    pairs = [(run.objective, theirs[name, limit].objective) for name, run in ours.items()]
    outcomes = Counter(compare_objectives(our, their) for our, their in pairs)
    our_vehicles = sum(our.vehicles_used for our, _ in pairs)
    their_vehicles = sum(their.vehicles_used for _, their in pairs)
    return (
        f"- Against OR-Tools with {limit} s, RouteWise is better on {outcomes[Outcome.BETTER]}, "
        f"equal on {outcomes[Outcome.EQUAL]} and worse on {outcomes[Outcome.WORSE]} of "
        f"{len(pairs)}. Vehicles in total: {our_vehicles} against {their_vehicles}."
    )


def main(arguments: list[str]) -> None:
    if arguments not in ([], ["--report-only"]):
        sys.exit("Usage: python -m app.benchmarks.comparison [--report-only]")
    reference_adapter = TypeAdapter(OrToolsReport)
    if not arguments:
        from app.benchmarks import or_tools

        runs: list[OrToolsRun] = []
        paths = sorted(INSTANCE_DIR.glob("*.txt"))
        for run in run_or_tools(paths, TIME_LIMITS_SECONDS):
            runs.append(run)
            print(f"{run.instance:8}{run.time_limit_seconds:>3} s   {_result(run)}", flush=True)
        report = OrToolsReport(
            objective_mode=OBJECTIVE_MODE,
            solver_version=or_tools.solver_version(),
            scale=or_tools.SCALE,
            rounding=or_tools.ROUNDING,
            first_solution=or_tools.FIRST_SOLUTION,
            metaheuristic=or_tools.METAHEURISTIC,
            seed=None,
            python=platform.python_version(),
            machine=f"{platform.system()} {platform.machine()}",
            processor=platform.processor(),
            runs=tuple(runs),
        )
        OR_TOOLS_PATH.write_bytes(reference_adapter.dump_json(report, indent=1) + b"\n")

    routewise = TypeAdapter(BenchmarkReport).validate_json(RESULTS_PATH.read_bytes())
    reference = reference_adapter.validate_json(OR_TOOLS_PATH.read_bytes())
    REPORT_PATH.write_text(render_comparison(routewise, reference), encoding="utf-8", newline="\n")
    print(f"Saved {REPORT_PATH}")


if __name__ == "__main__":
    main(sys.argv[1:])
