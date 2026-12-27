import logging
from dataclasses import dataclass
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict

from app.domain.models import ObjectiveMode, Scenario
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
class DrawnPlanRun(PlanRun):
    """`route_paths` is null for scenarios that are not on real roads."""

    route_paths: tuple[RoutePath, ...] | None


def create_app(scenario_dir: Path = SCENARIO_DIR, road_map_path: Path = ROAD_MAP_PATH) -> FastAPI:
    """Load every bundled scenario and its travel costs up front, so bad data stops startup."""
    scenarios = load_scenarios(scenario_dir)
    road_map = load_road_map(road_map_path)
    costs = {scenario.id: prepare_costs(scenario, road_map) for scenario in scenarios.values()}
    streets = street_map(road_map)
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
    def get_scenario(scenario_id: str) -> Scenario:
        return find_scenario(scenario_id)

    @app.get("/api/road-map")
    def get_road_map() -> StreetMap:
        return streets

    @app.post("/api/plans")
    def create_plan(request: PlanRequest) -> DrawnPlanRun:
        scenario = find_scenario(request.scenario_id)
        travel = costs[scenario.id]
        run = run_planner(scenario, travel, request.algorithm, request.objective_mode)
        paths = (
            trace_routes(scenario, run.plan, travel, road_map)
            if isinstance(travel, RoadCosts)
            else None
        )
        return DrawnPlanRun(
            run.plan, run.objective, run.steps, run.seed, run.runtime_seconds, route_paths=paths
        )

    return app


app = create_app()
