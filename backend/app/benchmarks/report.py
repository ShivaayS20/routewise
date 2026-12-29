"""Check every saved benchmark result and write the benchmark report.

Usage, from `backend`: python -m app.benchmarks.report
"""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date
from hashlib import sha256
from math import isclose
from pathlib import Path
from statistics import mean

from pydantic import TypeAdapter

from app.benchmarks.comparison import (
    OR_TOOLS_PATH,
    OrToolsReport,
    OrToolsRun,
    Outcome,
    compare_objectives,
)
from app.benchmarks.runner import (
    BENCHMARK_DIR,
    INSTANCE_DIR,
    OBJECTIVE_MODE,
    REPETITIONS,
    RESULTS_PATH,
    BenchmarkReport,
    BenchmarkRun,
)
from app.benchmarks.solomon import load_solomon
from app.domain.models import ObjectiveMode, PlanStatus
from app.domain.objective import measure
from app.domain.plan_validation import validate_plan
from app.optimization.evaluation import Problem, assemble_plan
from app.planner import DEFAULT_SEARCH, Algorithm
from app.routing.costs import PlanarCosts

BEST_KNOWN_PATH = BENCHMARK_DIR / "best_known.json"
REPORT_PATH = BENCHMARK_DIR / "results" / "report.md"

_METHOD_LABELS = {
    Algorithm.NEAREST_FEASIBLE: "Baseline",
    Algorithm.CLARKE_WRIGHT: "Savings",
    Algorithm.CLARKE_WRIGHT_TWO_OPT: "Savings, 2-opt",
    Algorithm.CLARKE_WRIGHT_LOCAL_SEARCH: "Full improvement",
    Algorithm.ADAPTIVE_SEARCH: "Adaptive search",
}

Run = BenchmarkRun | OrToolsRun


@dataclass(frozen=True, slots=True)
class BestKnownResult:
    vehicles: int
    distance: float


@dataclass(frozen=True, slots=True)
class BestKnown:
    objective_mode: ObjectiveMode
    source: str
    url: str
    accessed: date
    distance_decimals: int
    results: dict[str, BestKnownResult]


@dataclass(frozen=True, slots=True)
class Gap:
    """Distance to the best-known result.

    `distance_percent` is null when the vehicle counts differ, because a plan with more vehicles
    can be shorter without being better.
    """

    extra_vehicles: int
    distance_percent: float | None


@dataclass(frozen=True, slots=True)
class MethodSummary:
    """One method's totals over the benchmark instances.

    `extra_vehicles` is the total above the best-known results, over fully served instances.
    `distance_gap_percent` is the average over the `distance_gap_instances` instances solved with
    the best-known number of vehicles.
    """

    method: str
    instances: int
    fully_served_instances: int
    customers: int
    served_customers: int
    vehicles: int
    distance: float
    extra_vehicles: int
    distance_gap_percent: float | None
    distance_gap_instances: int
    average_seconds: float


@dataclass(frozen=True, slots=True)
class InstanceResult:
    """The adaptive search against OR-Tools' longest search. `outcome` is RouteWise's."""

    instance: str
    vehicles: int
    distance: float
    seconds: float
    reference_vehicles: int
    reference_distance: float
    reference_seconds: float
    best_vehicles: int
    best_distance: float
    outcome: Outcome


class ResultMismatchError(RuntimeError):
    """A saved result differs from what its own routes and instance file give."""


def recheck(run: Run, instance_path: Path) -> None:
    """Rebuild the plan from its routes alone, validate it and compare every saved figure."""

    def fail(reason: str) -> ResultMismatchError:
        return ResultMismatchError(f"{run.instance}: {reason}")

    if sha256(instance_path.read_bytes()).hexdigest() != run.instance_sha256:
        raise fail("the instance file has changed since the run")
    scenario = load_solomon(instance_path)
    costs = PlanarCosts(scenario)
    problem = Problem(scenario, costs, OBJECTIVE_MODE)
    orders = {order.id: order for order in scenario.orders}
    routes = []
    # Vehicles in an instance are identical, so routes can be given to them in any order.
    for vehicle, order_ids in zip(scenario.vehicles, run.routes, strict=False):
        route = problem.build(vehicle, [orders[order_id] for order_id in order_ids])
        if route is None:
            raise fail(f"route {', '.join(order_ids)} is infeasible")
        routes.append(route)
    if len(routes) != len(run.routes):
        raise fail("more routes than vehicles")

    plan = assemble_plan(scenario, "recheck", OBJECTIVE_MODE, routes, costs)
    if violations := validate_plan(scenario, plan, costs):
        raise fail("; ".join(violation.message for violation in violations))
    actual, saved = measure(plan), run.objective
    same_counts = (actual.served_orders, actual.unserved_orders, actual.vehicles_used) == (
        saved.served_orders,
        saved.unserved_orders,
        saved.vehicles_used,
    )
    same_totals = isclose(actual.distance, saved.distance) and isclose(
        actual.duration, saved.duration
    )
    if not (same_counts and same_totals and plan.status is run.status):
        raise fail("saved figures do not match the routes")


def gap(run: Run, best_known: BestKnown) -> Gap | None:
    """Compare with the best-known result, or return None if some customers are not served."""
    if best_known.objective_mode is not OBJECTIVE_MODE:
        raise ValueError("the best-known results use a different objective")
    if run.status is PlanStatus.NO_FEASIBLE_SOLUTION:
        return None
    best = best_known.results[run.instance]
    extra_vehicles = run.objective.vehicles_used - best.vehicles
    if extra_vehicles:
        return Gap(extra_vehicles, None)
    # Published distances are rounded, so finer differences mean nothing.
    distance = round(run.objective.distance, best_known.distance_decimals)
    return Gap(0, 100 * (distance - best.distance) / best.distance)


def _series(routewise: BenchmarkReport, reference: OrToolsReport) -> dict[str, list[Run]]:
    """Return one run for each instance and method, with the longest OR-Tools search last."""
    longest_limit = max(run.time_limit_seconds for run in reference.runs)
    or_tools_label = f"OR-Tools, {longest_limit} s"
    series: dict[str, list[Run]] = {
        label: [
            run
            for run in routewise.runs
            if run.algorithm is algorithm and run.search in (None, DEFAULT_SEARCH)
        ]
        for algorithm, label in _METHOD_LABELS.items()
    }
    series[or_tools_label] = [
        run for run in reference.runs if run.time_limit_seconds == longest_limit
    ]
    return series


def summarise(
    routewise: BenchmarkReport, reference: OrToolsReport, best_known: BestKnown
) -> list[MethodSummary]:
    return [
        _summarise(label, runs, best_known) for label, runs in _series(routewise, reference).items()
    ]


def instance_results(
    routewise: BenchmarkReport, reference: OrToolsReport, best_known: BestKnown
) -> list[InstanceResult]:
    series = _series(routewise, reference)
    *_, or_tools_label = series
    theirs = {run.instance: run for run in series[or_tools_label]}
    results = []
    for ours in series[_METHOD_LABELS[Algorithm.ADAPTIVE_SEARCH]]:
        their, best = theirs[ours.instance], best_known.results[ours.instance]
        results.append(
            InstanceResult(
                instance=ours.instance,
                vehicles=ours.objective.vehicles_used,
                distance=ours.objective.distance,
                seconds=ours.runtime_seconds,
                reference_vehicles=their.objective.vehicles_used,
                reference_distance=their.objective.distance,
                reference_seconds=their.runtime_seconds,
                best_vehicles=best.vehicles,
                best_distance=best.distance,
                outcome=compare_objectives(ours.objective, their.objective),
            )
        )
    return results


def _summarise(label: str, runs: Sequence[Run], best_known: BestKnown) -> MethodSummary:
    gaps = [found for run in runs if (found := gap(run, best_known))]
    percents = [g.distance_percent for g in gaps if g.distance_percent is not None]
    served = sum(run.objective.served_orders for run in runs)
    return MethodSummary(
        method=label,
        instances=len(runs),
        fully_served_instances=len(gaps),
        customers=served + sum(run.objective.unserved_orders for run in runs),
        served_customers=served,
        vehicles=sum(run.objective.vehicles_used for run in runs),
        distance=sum(run.objective.distance for run in runs),
        extra_vehicles=sum(g.extra_vehicles for g in gaps),
        distance_gap_percent=mean(percents) if percents else None,
        distance_gap_instances=len(percents),
        average_seconds=mean(run.runtime_seconds for run in runs),
    )


def render_report(
    routewise: BenchmarkReport, reference: OrToolsReport, best_known: BestKnown
) -> str:
    series = _series(routewise, reference)
    *_, or_tools_label = series
    full = _METHOD_LABELS[Algorithm.CLARKE_WRIGHT_LOCAL_SEARCH]
    adaptive = _METHOD_LABELS[Algorithm.ADAPTIVE_SEARCH]
    instances = [run.instance for run in series[full]]
    if any([run.instance for run in runs] != instances for runs in series.values()):
        raise ValueError("the methods were not run on the same instances")

    return "\n".join(
        [
            "# Benchmark report",
            "",
            "Generated by `python -m app.benchmarks.report`. Every figure is recalculated from the "
            "saved routes and the original instance files, and must match the saved result.",
            "",
            f"The benchmark is {len(instances)} of Solomon's 56 instances with 100 customers. The "
            "goal is to serve everyone, then use the fewest vehicles, then drive the shortest "
            "distance.",
            "",
            "## Overall",
            "",
            *_overall_table(series, best_known),
            "",
            "- **Fully served** counts instances where every customer is served. Other instances "
            "have no gap, and make a method's totals look better than they are.",
            "- **Extra vehicles** is the total above the best-known results, over fully served "
            "instances.",
            "- **Distance gap** is the average over instances solved with the best-known number "
            "of vehicles, with their count in brackets. Averages over different instances cannot "
            "be compared with each other.",
            "",
            "## By group",
            "",
            "Average vehicles / average distance. Groups differ in how customers are spread "
            "(C clustered, R random, RC mixed) and in whether shifts are short (1) or long (2).",
            "",
            *_group_table(
                {name: series[name] for name in (full, adaptive, or_tools_label)}, best_known
            ),
            "",
            "## By instance",
            "",
            "Vehicles / distance.",
            "",
            *_instance_table(series, instances, best_known),
            "",
            "## Gap to best known, by instance",
            "",
            "A distance gap is shown only when the number of vehicles is the same.",
            "",
            *_gap_table(series, instances, best_known),
            "",
            "## Adaptive search with other seeds",
            "",
            "Vehicles / distance. The search uses chance, so the seed matters. All other tables "
            f"use seed {DEFAULT_SEARCH.seed}, which is also the one the application uses. It was "
            "fixed before these runs, not picked for its results.",
            "",
            *_seed_table(routewise, best_known),
            "",
            "## Reading the results",
            "",
            f"- **Best-known results** come from {best_known.source} ([link]({best_known.url}), "
            f"read on {best_known.accessed}). They use the same goal and are rounded to "
            f"{best_known.distance_decimals} decimals. The paper does not cite where it took them "
            "from, and newer records may exist.",
            "- **No result here is proven to be the best possible.**",
            "- **This is a subset.** It does not describe the whole benchmark.",
            "- **Times** compare Python with OR-Tools' C++ search, and OR-Tools always uses its "
            "full time limit. The [comparison](comparison.md) lists all differences.",
            "",
            "## Reproducing a result",
            "",
            "From `backend`, `python -m app.benchmarks.runner C101` reruns every RouteWise method "
            "on one instance. Without a name it reruns everything and replaces `solomon.json`. "
            "`python -m app.benchmarks.comparison` does the same for OR-Tools.",
            "",
            "Each saved result holds the instance name and SHA-256, method, seed, routes, "
            "measured figures and runtime. RouteWise results also hold every planning step.",
            "",
            f"- **RouteWise:** no time limit. Each method ran {REPETITIONS} times with identical "
            "plans, and the time shown is the median. The adaptive search ran once for each seed, "
            "always with the same number of rounds, so a seed gives the same plan again. "
            "Its settings were chosen on 12 other Solomon instances, not on the ones here. "
            f"Python {routewise.python}, {routewise.machine}, {routewise.processor}.",
            f"- **OR-Tools {reference.solver_version}:** one run per instance and time limit, so "
            "another run can give somewhat different distances. "
            f"First solution `{reference.first_solution}`, search `{reference.metaheuristic}`, no "
            f"random seed setting. Python {reference.python}, {reference.machine}, "
            f"{reference.processor}.",
            f"- **Distances:** {routewise.distances}.",
            "",
        ]
    )


def _seed_table(routewise: BenchmarkReport, best_known: BestKnown) -> list[str]:
    by_seed: dict[int, dict[str, BenchmarkRun]] = {}
    for run in routewise.runs:
        if run.search:
            by_seed.setdefault(run.search.seed, {})[run.instance] = run
    rows = []
    for instance in next(iter(by_seed.values())):
        known = best_known.results[instance]
        found = [runs[instance].objective for runs in by_seed.values()]
        rows.append(
            [
                instance,
                *(f"{o.vehicles_used} / {o.distance:.2f}" for o in found),
                f"{known.vehicles} / {known.distance:.2f}",
            ]
        )
    totals = [[run.objective for run in runs.values()] for runs in by_seed.values()]
    best = best_known.results.values()
    rows.append(
        [
            "**Total**",
            *(
                f"{sum(o.vehicles_used for o in t)} / {sum(o.distance for o in t):.2f}"
                for t in totals
            ),
            f"{sum(b.vehicles for b in best)} / {sum(b.distance for b in best):.2f}",
        ]
    )
    return _table(["Instance", *(f"Seed {seed}" for seed in by_seed), "Best known"], rows)


def _overall_table(series: dict[str, list[Run]], best_known: BestKnown) -> list[str]:
    rows = []
    for label, runs in series.items():
        found = _summarise(label, runs, best_known)
        percent = found.distance_gap_percent
        rows.append(
            [
                label,
                f"{found.fully_served_instances} of {found.instances}",
                f"{found.served_customers} of {found.customers}",
                f"{found.vehicles}",
                f"{found.distance:.2f}",
                f"{found.extra_vehicles}",
                "none" if percent is None else f"{percent:+.2f}% ({found.distance_gap_instances})",
                f"{found.average_seconds:.2f} s",
            ]
        )
    headings = [
        "Method",
        "Fully served",
        "Customers",
        "Vehicles",
        "Distance",
        "Extra vehicles",
        "Distance gap",
        "Average time",
    ]
    return _table(headings, rows)


def _group_table(series: dict[str, list[Run]], best_known: BestKnown) -> list[str]:
    def average(vehicles: Sequence[float], distances: Sequence[float]) -> str:
        return f"{mean(vehicles):.1f} / {mean(distances):.2f}"

    groups: dict[str, list[str]] = {}
    for instance in (run.instance for run in next(iter(series.values()))):
        groups.setdefault(instance[:-2], []).append(instance)
    rows = []
    for group, instances in groups.items():
        row = [group, ", ".join(instances)]
        for runs in series.values():
            found = [run.objective for run in runs if run.instance in instances]
            complete = all(objective.unserved_orders == 0 for objective in found)
            row.append(
                average([o.vehicles_used for o in found], [o.distance for o in found])
                if complete
                else "not fully served"
            )
        best = [best_known.results[instance] for instance in instances]
        row.append(average([b.vehicles for b in best], [b.distance for b in best]))
        rows.append(row)
    return _table(["Group", "Instances", *series, "Best known"], rows)


def _instance_table(
    series: dict[str, list[Run]], instances: list[str], best_known: BestKnown
) -> list[str]:
    rows = []
    for index, instance in enumerate(instances):
        best = best_known.results[instance]
        row = [instance]
        for runs in series.values():
            objective = runs[index].objective
            missing = objective.unserved_orders
            note = f" ({missing} unserved)" if missing else ""
            row.append(f"{objective.vehicles_used} / {objective.distance:.2f}{note}")
        rows.append([*row, f"{best.vehicles} / {best.distance:.2f}"])
    return _table(["Instance", *series, "Best known"], rows)


def _gap_table(
    series: dict[str, list[Run]], instances: list[str], best_known: BestKnown
) -> list[str]:
    def describe(found: Gap | None) -> str:
        if found is None:
            return "not fully served"
        if found.distance_percent is not None:
            return f"{found.distance_percent:+.2f}%"
        return f"{found.extra_vehicles:+d} vehicle{'s' if abs(found.extra_vehicles) > 1 else ''}"

    rows = [
        [instance, *(describe(gap(runs[index], best_known)) for runs in series.values())]
        for index, instance in enumerate(instances)
    ]
    return _table(["Instance", *series], rows)


def _table(headings: list[str], rows: list[list[str]]) -> list[str]:
    return [f"| {' | '.join(cells)} |" for cells in (headings, ["---"] * len(headings), *rows)]


def load_saved_results() -> tuple[BenchmarkReport, OrToolsReport, BestKnown]:
    return (
        TypeAdapter(BenchmarkReport).validate_json(RESULTS_PATH.read_bytes()),
        TypeAdapter(OrToolsReport).validate_json(OR_TOOLS_PATH.read_bytes()),
        TypeAdapter(BestKnown).validate_json(BEST_KNOWN_PATH.read_bytes()),
    )


def main() -> None:
    routewise, reference, best_known = load_saved_results()
    runs: list[Run] = [*routewise.runs, *reference.runs]
    for run in runs:
        recheck(run, INSTANCE_DIR / f"{run.instance}.txt")
    text = render_report(routewise, reference, best_known)
    REPORT_PATH.write_text(text, encoding="utf-8", newline="\n")
    print(f"Checked {len(runs)} results and saved {REPORT_PATH}")


if __name__ == "__main__":
    main()
