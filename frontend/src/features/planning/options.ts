import type { Algorithm, ObjectiveMode } from "../../types";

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

export function methodLabel(algorithm: string): string {
  return METHODS.find(({ value }) => value === algorithm)?.label ?? algorithm;
}
