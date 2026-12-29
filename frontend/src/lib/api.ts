import type {
  BenchmarkSummary,
  ExportFormat,
  PlanComparison,
  PlanJob,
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

export const getBenchmarks = (signal: AbortSignal) =>
  request<BenchmarkSummary>("/benchmarks", { signal });

export const getRoadMap = (signal: AbortSignal) => request<RoadMap>("/road-map", { signal });

const post = <T>(path: string, body?: unknown, signal?: AbortSignal) =>
  request<T>(path, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
    signal,
  });

const planPath = (id: string) => `/plans/${encodeURIComponent(id)}`;

export interface FinishedPlan {
  id: string;
  run: PlanRun;
}

const FIRST_WAIT_MS = 50;
const LONGEST_WAIT_MS = 500;

/** Starts a plan and follows it until it ends. Aborting also stops it on the server. */
export async function runPlan(
  plan: PlanRequest,
  signal: AbortSignal,
  onProgress: (progress: number) => void,
): Promise<FinishedPlan> {
  // Not aborted along with the rest: without the plan's ID it could not be stopped.
  let job = await post<PlanJob>("/plans", plan);
  const path = planPath(job.id);
  try {
    for (let wait = FIRST_WAIT_MS; ; wait = Math.min(wait * 2, LONGEST_WAIT_MS)) {
      signal.throwIfAborted();
      if (job.status !== "queued" && job.status !== "running") break;
      onProgress(job.progress);
      await new Promise((resolve) => setTimeout(resolve, wait));
      signal.throwIfAborted();
      job = await request<PlanJob>(path, { signal });
    }
  } catch (error) {
    // Best effort: a plan that cannot be stopped ends by itself.
    if (signal.aborted) post(`${path}/cancel`).catch(() => undefined);
    throw error;
  }
  if (!job.result) throw new ApiError(job.error ?? "Planning was cancelled.");
  return { id: job.id, run: job.result };
}

export const comparePlans = (firstId: string, secondId: string, signal: AbortSignal) =>
  post<PlanComparison>("/plans/compare", { first_id: firstId, second_id: secondId }, signal);

export const exportUrl = (planId: string, format: ExportFormat) =>
  `/api${planPath(planId)}/export?format=${format}`;
