import logging
from dataclasses import dataclass, fields
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict

from app.domain.models import ObjectiveMode, Scenario
from app.domain.objective import LoadSummary, measure_load
from app.forecasting.planning import (
    DemandForecast,
    load_forecasts,
    overloaded_vehicles,
    with_forecast,
)
from app.planner import Algorithm, InvalidPlanError, PlanRun, run_planner
from app.routing.geometry import (
    RoutePath,
    RoutePathError,
    StreetMap,
    street_map,
    trace_routes,
)
from app.routing.road_map import ROAD_MAP_PATH, load_road_map, prepare_costs
from app.routing.road_network import RoadCosts
from app.scenarios import SCENARIO_DIR, load_scenarios

logger = logging.getLogger(__name__)


class Health(BaseModel):
    status: str


class ScenarioSummary(BaseModel):
    id: str
    name: str
    description: str
    is_demonstration_data: bool
    order_count: int
    vehicle_count: int


class PlanRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    scenario_id: str
    algorithm: Algorithm = Algorithm.NEAREST_FEASIBLE
    objective_mode: ObjectiveMode = ObjectiveMode.OPERATIONAL_DISTANCE


@dataclass(frozen=True, slots=True)
class ScenarioDetail(Scenario):
    """`forecast` is null for scenarios without a demand history."""

    forecast: DemandForecast | None


@dataclass(frozen=True, slots=True)
class PlanResult(PlanRun):
    """`route_paths` is null for scenarios that are not on real roads."""

    load: LoadSummary
    route_paths: tuple[RoutePath, ...] | None


@dataclass(frozen=True, slots=True)
class DemandComparison:
    """The same method and goal, run on the planned orders and on forecast demand.

    `overloaded_vehicles` could not carry their planned-order routes if the forecast were right.
    """

    planned: PlanResult
    forecast: PlanResult
    overloaded_vehicles: tuple[str, ...]


def create_app(scenario_dir: Path = SCENARIO_DIR, road_map_path: Path = ROAD_MAP_PATH) -> FastAPI:
    """Load every bundled scenario and its travel costs up front, so bad data stops startup."""
    scenarios = load_scenarios(scenario_dir)
    road_map = load_road_map(road_map_path)
    costs = {scenario.id: prepare_costs(scenario, road_map) for scenario in scenarios.values()}
    streets = street_map(road_map)
    forecasts = load_forecasts(scenarios.values())
    app = FastAPI(title="RouteWise", version="0.1.0")
    app.add_middleware(GZipMiddleware)

    def find_scenario(scenario_id: str) -> Scenario:
        if scenario_id not in scenarios:
            raise HTTPException(404, f"Scenario '{scenario_id}' does not exist.")
        return scenarios[scenario_id]

    @app.exception_handler(InvalidPlanError)
    @app.exception_handler(RoutePathError)
    def report_invalid_plan(_: Request, error: Exception) -> JSONResponse:
        logger.error("%s", error)
        detail = "The planner produced a plan that failed validation, so it was discarded."
        return JSONResponse({"detail": detail}, status_code=500)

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

    def plan(scenario: Scenario, request: PlanRequest) -> PlanResult:
        travel = costs[scenario.id]
        run = run_planner(scenario, travel, request.algorithm, request.objective_mode)
        return PlanResult(
            run.plan,
            run.objective,
            run.steps,
            run.search,
            run.runtime_seconds,
            load=measure_load(scenario, run.plan),
            route_paths=trace_routes(scenario, run.plan, travel, road_map)
            if isinstance(travel, RoadCosts)
            else None,
        )

    @app.post("/api/plans")
    def create_plan(request: PlanRequest) -> PlanResult:
        return plan(find_scenario(request.scenario_id), request)

    @app.post("/api/demand-comparisons")
    def compare_demand(request: PlanRequest) -> DemandComparison:
        scenario = find_scenario(request.scenario_id)
        if scenario.id not in forecasts:
            raise HTTPException(409, f"{scenario.name} has no demand history to forecast from.")
        expected = with_forecast(scenario, forecasts[scenario.id])
        planned = plan(scenario, request)
        return DemandComparison(
            planned, plan(expected, request), overloaded_vehicles(expected, planned.plan)
        )

    return app


app = create_app()
