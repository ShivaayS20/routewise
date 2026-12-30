import os
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass, fields, replace
from datetime import datetime
from enum import StrEnum
from pathlib import Path

from fastapi import FastAPI, HTTPException, Response
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field, TypeAdapter

from app.benchmarks.report import (
    InstanceResult,
    MethodSummary,
    instance_results,
    load_saved_results,
    summarise,
)
from app.domain.models import ObjectiveMode, Scenario
from app.domain.objective import LoadSummary, RouteSummary, measure_load, summarise_routes
from app.export import plan_csv
from app.forecasting.planning import (
    DemandForecast,
    load_forecasts,
    overloaded_vehicles,
    with_forecast,
)
from app.jobs import Job, JobRunner, JobStatus, Report, TooManyJobsError
from app.optimization.evaluation import UnservedDetail, explain_unserved
from app.planner import DEFAULT_SEARCH, Algorithm, PlanRun, run_planner
from app.routing.geometry import (
    RoutePath,
    StreetMap,
    street_map,
    trace_routes,
)
from app.routing.road_map import ROAD_MAP_PATH, load_road_map, prepare_costs
from app.routing.road_network import RoadCosts
from app.scenarios import SCENARIO_DIR, load_scenarios


class Health(BaseModel):
    status: str


class ScenarioSummary(BaseModel):
    id: str
    name: str
    description: str
    is_demonstration_data: bool
    order_count: int
    vehicle_count: int


class Demand(StrEnum):
    PLANNED = "planned"
    FORECAST = "forecast"


class SearchOptions(BaseModel):
    """What can be changed about the adaptive search. Other methods ignore it."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    seed: int = Field(default=DEFAULT_SEARCH.seed, ge=0, le=999_999)
    rounds: int = Field(default=DEFAULT_SEARCH.rounds, ge=100, le=5000)


class PlanRequest(BaseModel):
    """`vehicle_ids` are the vehicles that may be used. Null means the whole fleet."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    scenario_id: str
    algorithm: Algorithm = Algorithm.NEAREST_FEASIBLE
    objective_mode: ObjectiveMode = ObjectiveMode.OPERATIONAL_DISTANCE
    demand: Demand = Demand.PLANNED
    vehicle_ids: tuple[str, ...] | None = Field(default=None, min_length=1)
    search: SearchOptions = SearchOptions()


@dataclass(frozen=True, slots=True)
class ScenarioDetail(Scenario):
    """`forecast` is null for scenarios without a demand history."""

    forecast: DemandForecast | None


@dataclass(frozen=True, slots=True)
class PlanResult(PlanRun):
    """`route_paths` is null for scenarios that are not on real roads."""

    load: LoadSummary
    route_summaries: tuple[RouteSummary, ...]
    unserved_details: tuple[UnservedDetail, ...]
    route_paths: tuple[RoutePath, ...] | None


@dataclass(frozen=True, slots=True)
class PlanJob:
    """A planning run. `result` is null until it is finished, and `error` unless it failed."""

    id: str
    created_at: datetime
    request: PlanRequest
    status: JobStatus
    progress: float
    error: str | None
    result: PlanResult | None


@dataclass(frozen=True, slots=True)
class PlanExport:
    """Everything needed to check a plan again: `scenario` has the demand that was planned."""

    run_id: str
    created_at: datetime
    request: PlanRequest
    scenario: Scenario
    result: PlanResult
    map_credit: str | None


class CompareRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    first_id: str
    second_id: str


@dataclass(frozen=True, slots=True)
class PlanComparison:
    """How the second plan differs from the first.

    The changes are shares, such as -0.1 for 10% less. They are null when the plans do not deliver
    the same orders and amounts, because more driving may then only mean more deliveries.
    `overloaded_vehicles` could not carry their route in the first plan with the second's demand.
    """

    same_deliveries: bool
    distance_change: float | None
    duration_change: float | None
    overloaded_vehicles: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class BenchmarkSummary:
    description: str
    methods: tuple[MethodSummary, ...]
    instances: tuple[InstanceResult, ...]


class ExportFormat(StrEnum):
    CSV = "csv"
    JSON = "json"


def create_app(
    scenario_dir: Path = SCENARIO_DIR,
    road_map_path: Path = ROAD_MAP_PATH,
    web_dir: Path | None = None,
) -> FastAPI:
    """Load every bundled scenario and its travel costs up front, so bad data stops startup.

    `web_dir` holds the built web interface, for running everything on one port.
    """
    scenarios = load_scenarios(scenario_dir)
    road_map = load_road_map(road_map_path)
    costs = {scenario.id: prepare_costs(scenario, road_map) for scenario in scenarios.values()}
    streets = street_map(road_map)
    forecasts = load_forecasts(scenarios.values())
    saved_results = load_saved_results()
    benchmarks = BenchmarkSummary(
        "12 of Solomon's 56 instances with 100 customers: serve everyone, then use the fewest "
        "vehicles, then drive the shortest distance.",
        tuple(summarise(*saved_results)),
        tuple(instance_results(*saved_results)),
    )

    def scenario_for(request: PlanRequest) -> Scenario:
        scenario = scenarios[request.scenario_id]
        if request.demand is Demand.FORECAST:
            scenario = with_forecast(scenario, forecasts[scenario.id])
        if request.vehicle_ids is not None:
            chosen = tuple(v for v in scenario.vehicles if v.id in request.vehicle_ids)
            scenario = replace(scenario, vehicles=chosen)
        return scenario

    def make_plan(request: PlanRequest, report: Report) -> PlanResult:
        scenario = scenario_for(request)
        travel = costs[scenario.id]
        run = run_planner(
            scenario,
            travel,
            request.algorithm,
            request.objective_mode,
            replace(DEFAULT_SEARCH, seed=request.search.seed, rounds=request.search.rounds),
            report,
        )
        return PlanResult(
            run.plan,
            run.objective,
            run.steps,
            run.search,
            run.runtime_seconds,
            load=measure_load(scenario, run.plan),
            route_summaries=summarise_routes(scenario, run.plan),
            unserved_details=explain_unserved(scenario, run.plan, travel),
            route_paths=trace_routes(scenario, run.plan, travel, road_map)
            if isinstance(travel, RoadCosts)
            else None,
        )

    runner = JobRunner(make_plan)

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        yield
        runner.shut_down()

    app = FastAPI(title="RouteWise", version="0.1.0", lifespan=lifespan)
    app.add_middleware(GZipMiddleware)

    def find_scenario(scenario_id: str) -> Scenario:
        if scenario_id not in scenarios:
            raise HTTPException(404, f"Scenario '{scenario_id}' does not exist.")
        return scenarios[scenario_id]

    def find_job(job_id: str) -> Job[PlanRequest, PlanResult]:
        if job := runner.find(job_id):
            return job
        raise HTTPException(404, "This plan is no longer stored. Run planning again.")

    def find_result(job_id: str) -> tuple[Job[PlanRequest, PlanResult], PlanResult]:
        job = find_job(job_id)
        if job.result is None:
            raise HTTPException(409, f"This plan has no result: it is {job.status}.")
        return job, job.result

    def describe(job: Job[PlanRequest, PlanResult]) -> PlanJob:
        # The status is read first: a job seen as finished then always has its result.
        status = job.status
        return PlanJob(
            job.id, job.created_at, job.request, status, job.progress, job.error, job.result
        )

    @app.get("/api/health")
    def health() -> Health:
        return Health(status="ok")

    @app.get("/api/scenarios")
    def list_scenarios() -> list[ScenarioSummary]:
        return [
            ScenarioSummary(
                id=scenario.id,
                name=scenario.name,
                description=scenario.description,
                is_demonstration_data=scenario.is_demonstration_data,
                order_count=len(scenario.orders),
                vehicle_count=len(scenario.vehicles),
            )
            for scenario in scenarios.values()
        ]

    @app.get("/api/scenarios/{scenario_id}")
    def get_scenario(scenario_id: str) -> ScenarioDetail:
        scenario = find_scenario(scenario_id)
        values = {field.name: getattr(scenario, field.name) for field in fields(scenario)}
        return ScenarioDetail(**values, forecast=forecasts.get(scenario_id))

    @app.get("/api/road-map")
    def get_road_map() -> StreetMap:
        return streets

    @app.get("/api/benchmarks")
    def get_benchmarks() -> BenchmarkSummary:
        return benchmarks

    @app.post("/api/plans", status_code=202)
    def create_plan(request: PlanRequest) -> PlanJob:
        """Start planning. Poll the plan by its ID until it is finished."""
        scenario = find_scenario(request.scenario_id)
        if request.demand is Demand.FORECAST and scenario.id not in forecasts:
            raise HTTPException(409, f"{scenario.name} has no demand history to forecast from.")
        known = {vehicle.id for vehicle in scenario.vehicles}
        for vehicle_id in request.vehicle_ids or ():
            if vehicle_id not in known:
                raise HTTPException(422, f"{scenario.name} has no vehicle '{vehicle_id}'.")
        try:
            return describe(runner.submit(request))
        except TooManyJobsError:
            raise HTTPException(503, "Too many plans are waiting. Try again shortly.") from None

    @app.get("/api/plans/{plan_id}")
    def get_plan(plan_id: str) -> PlanJob:
        return describe(find_job(plan_id))

    @app.post("/api/plans/{plan_id}/cancel")
    def cancel_plan(plan_id: str) -> PlanJob:
        job = find_job(plan_id)
        runner.cancel(job)
        return describe(job)

    @app.post("/api/plans/compare")
    def compare_plans(request: CompareRequest) -> PlanComparison:
        first, first_result = find_result(request.first_id)
        second, second_result = find_result(request.second_id)
        if first.request.scenario_id != second.request.scenario_id:
            raise HTTPException(409, "Only plans for the same scenario can be compared.")
        same = first.request.demand is second.request.demand and _unserved(
            first_result
        ) == _unserved(second_result)
        # The first plan's own vehicles, carrying the second plan's demand.
        expected = first.request.model_copy(update={"demand": second.request.demand})
        before, after = first_result.objective, second_result.objective
        return PlanComparison(
            same_deliveries=same,
            distance_change=_change(before.distance, after.distance) if same else None,
            duration_change=_change(before.duration, after.duration) if same else None,
            overloaded_vehicles=overloaded_vehicles(scenario_for(expected), first_result.plan),
        )

    @app.get(
        "/api/plans/{plan_id}/export",
        response_class=Response,
        responses={200: {"content": {"text/csv": {}, "application/json": {}}}},
    )
    def export_plan(plan_id: str, format: ExportFormat) -> Response:
        job, result = find_result(plan_id)
        scenario = scenario_for(job.request)
        if format is ExportFormat.CSV:
            content, media_type = plan_csv(scenario, result.plan).encode(), "text/csv"
        else:
            credit = f"{road_map.attribution}, {road_map.licence}" if result.route_paths else None
            export = PlanExport(job.id, job.created_at, job.request, scenario, result, credit)
            content = TypeAdapter(PlanExport).dump_json(export, indent=2)
            media_type = "application/json"
        name = f"routewise-{scenario.id}-{job.request.algorithm}-{job.id[:8]}.{format}"
        return Response(
            content,
            media_type=media_type,
            headers={"Content-Disposition": f'attachment; filename="{name}"'},
        )

    if web_dir:
        app.mount("/", StaticFiles(directory=web_dir, html=True))
    return app


def _unserved(result: PlanResult) -> set[str]:
    return {order.order_id for order in result.plan.unserved}


def _change(before: float, after: float) -> float | None:
    return (after - before) / before if before else None


_web_dir = os.environ.get("ROUTEWISE_WEB_DIR")
app = create_app(web_dir=Path(_web_dir) if _web_dir else None)
