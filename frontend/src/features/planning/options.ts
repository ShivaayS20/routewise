import { formatDate, formatPercent } from "../../lib/format";
import type { FinishedPlan } from "../../lib/api";
import type {
  Algorithm,
  DemandForecast,
  ObjectiveMode,
  PlanRequest,
  PlanStatus,
  Scenario,
  UnservedReason,
} from "../../types";

/** A finished plan. `scenario` has the demand that was planned for, and the whole fleet. */
export interface PlannedResult extends FinishedPlan {
  request: PlanRequest;
  scenario: Scenario;
  fleetSize: number;
}

interface Option<T> {
  value: T;
  label: string;
  hint: string;
}

export const METHODS: readonly Option<Algorithm>[] = [
  {
    value: "nearest_feasible",
    label: "Baseline: nearest order first",
    hint: "Each vehicle drives to the nearest order it can still serve, whatever the goal.",
  },
  {
    value: "clarke_wright",
    label: "Clarke–Wright savings",
    hint: "Starts with one trip per order and joins the trips that save the most travel.",
  },
  {
    value: "clarke_wright_two_opt",
    label: "Clarke–Wright savings with 2-opt",
    hint: "Joins trips by savings, then reverses parts of each route where that helps.",
  },
  {
    value: "clarke_wright_local_search",
    label: "Clarke–Wright savings with full improvement",
    hint: "Also empties vehicles that are not needed and moves orders to better places.",
  },
  {
    value: "adaptive_search",
    label: "Adaptive search",
    hint:
      "Improves the previous method's plan by removing groups of orders and putting them back " +
      "better, thousands of times. This can take several seconds.",
  },
];

export const GOALS: readonly Option<ObjectiveMode>[] = [
  {
    value: "operational_distance",
    label: "Shortest distance",
    hint: "Serving orders comes first, then a low total distance.",
  },
  {
    value: "operational_duration",
    label: "Shortest route time",
    hint: "Serving orders comes first, then a low total route time, including waiting.",
  },
];

export type DemandSource = "planned" | "forecast";

export function demandOptions(forecast: DemandForecast): readonly Option<DemandSource>[] {
  return [
    {
      value: "planned",
      label: "Planned orders",
      hint: "Uses the amounts in the orders as they are.",
    },
    {
      value: "forecast",
      label: `Forecast for ${formatDate(forecast.day)}`,
      hint:
        "Uses expected amounts for the same orders, forecast from an invented demand history. " +
        `The method's error on past test days was ${formatPercent(forecast.test_wape)}.`,
    },
  ];
}

export function methodLabel(algorithm: string): string {
  return METHODS.find(({ value }) => value === algorithm)?.label ?? algorithm;
}

export const BASELINE: Algorithm = "nearest_feasible";

/** Names a plan by the choices it was made with. */
export function planLabel({ request, fleetSize }: PlannedResult): string {
  const goal = GOALS.find(({ value }) => value === request.objective_mode)?.label ?? "";
  return [
    methodLabel(request.algorithm),
    goal.toLowerCase(),
    request.demand === "forecast" ? "forecast demand" : "planned orders",
    fleetSize === 1 ? "1 vehicle" : `${fleetSize} vehicles`,
  ].join(", ");
}

export type SearchOptions = PlanRequest["search"];

// The same defaults and limits as the API, which checks them again.
export const DEFAULT_SEARCH: SearchOptions = { seed: 1, rounds: 1500 };
export const ROUNDS_LIMITS = { min: 100, max: 5000 };
export const SEED_LIMITS = { min: 0, max: 999_999 };

export function isValidSearch({ seed, rounds }: SearchOptions): boolean {
  const within = (value: number, { min, max }: { min: number; max: number }) =>
    Number.isInteger(value) && value >= min && value <= max;
  return within(seed, SEED_LIMITS) && within(rounds, ROUNDS_LIMITS);
}

export const STATUS_LABELS: Record<PlanStatus, string> = {
  optimal: "Proven optimal",
  feasible: "Feasible",
  best_known: "Matches best known",
  time_limit_reached: "Feasible, time limit reached",
  no_feasible_solution: "No feasible solution",
};

export const REASON_LABELS: Record<UnservedReason, string> = {
  capacity: "Demand is larger than any vehicle can carry",
  time_window: "No vehicle can arrive before the time window closes",
  shift: "No vehicle can serve it and return before its shift ends",
  unreachable: "No road path connects it to the depot",
  invalid_coordinate: "Its location is not near any road on the map",
  no_feasible_insertion: "No room was left in the planned routes",
};

// All are dark enough for white numbers.
const VEHICLE_COLOURS = [
  "#1d64b0",
  "#c2410c",
  "#15803d",
  "#7e22ce",
  "#be123c",
  "#0f766e",
  "#854d0e",
  "#334155",
];

/** Depends only on the vehicle's place in the fleet, so it stays the same between plans. */
export function vehicleColour(scenario: Scenario, vehicleId: string): string {
  const index = scenario.vehicles.findIndex(({ id }) => id === vehicleId);
  return VEHICLE_COLOURS[index % VEHICLE_COLOURS.length] ?? "#334155";
}
