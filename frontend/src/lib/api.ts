import type {
  DemandComparison,
  PlanRequest,
  PlanRun,
  RoadMap,
  Scenario,
  ScenarioSummary,
} from "../types";

export class ApiError extends Error {}

async function request<T>(path: string, init: RequestInit = {}): Promise<T> {
  let response: Response;
  try {
    response = await fetch(`/api${path}`, init);
  } catch (error) {
    if (init.signal?.aborted) throw error;
    throw new ApiError("Cannot reach the planning service. Check that it is running.");
  }
  if (!response.ok) throw new ApiError(await errorMessage(response));
  return (await response.json()) as T;
}

async function errorMessage(response: Response): Promise<string> {
  const body: unknown = await response.json().catch(() => null);
  if (body && typeof body === "object" && "detail" in body && typeof body.detail === "string") {
    return body.detail;
  }
  return response.status >= 500
    ? `The planning service is unavailable (HTTP ${response.status}).`
    : `The planning service rejected the request (HTTP ${response.status}).`;
}

export const listScenarios = (signal: AbortSignal) =>
  request<ScenarioSummary[]>("/scenarios", { signal });

export const getScenario = (id: string, signal: AbortSignal) =>
  request<Scenario>(`/scenarios/${encodeURIComponent(id)}`, { signal });

export const getRoadMap = (signal: AbortSignal) => request<RoadMap>("/road-map", { signal });

const post = <T>(path: string, body: PlanRequest, signal: AbortSignal) =>
  request<T>(path, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
    signal,
  });

export const createPlan = (plan: PlanRequest, signal: AbortSignal) =>
  post<PlanRun>("/plans", plan, signal);

export const compareDemand = (plan: PlanRequest, signal: AbortSignal) =>
  post<DemandComparison>("/demand-comparisons", plan, signal);
