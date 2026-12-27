import type { components } from "./api";

type Schemas = components["schemas"];

export type ScenarioSummary = Schemas["ScenarioSummary"];
export type Scenario = Schemas["Scenario"];
export type Algorithm = Schemas["Algorithm"];
export type ObjectiveMode = Schemas["ObjectiveMode"];
export type PlanRequest = Schemas["PlanRequest"];
export type PlanRun = Schemas["DrawnPlanRun"];
export type RoadMap = Schemas["StreetMap"];
export type Route = Schemas["Route"];
export type UnservedOrder = Schemas["UnservedOrder"];
export type PlanStatus = Schemas["PlanStatus"];
export type UnservedReason = Schemas["UnservedReason"];
