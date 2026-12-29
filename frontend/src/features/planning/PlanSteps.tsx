import { DataTable } from "../../components/DataTable";
import { formatDistance, formatDuration, formatRuntime } from "../../lib/format";
import type { PlanRun, Scenario } from "../../types";

const STEP_LABELS: Record<string, string> = {
  nearest_feasible: "Go to the nearest order",
  clarke_wright: "Join trips that save the most",
  two_opt: "Reverse parts of routes",
  eliminate_vehicles: "Empty vehicles that are not needed",
  relocate: "Move single orders",
  or_opt: "Move short runs of orders",
  adaptive_search: "Remove and reinsert groups of orders",
};

/** Shows what each step of the method changed. Every step's plan was checked as well. */
export function PlanSteps({ scenario, run }: { scenario: Scenario; run: PlanRun }) {
  return (
    <details className="steps">
      <summary>How this plan was made</summary>
      <DataTable
        caption="The plan after each step"
        headings={["Step", "Vehicles", "Distance", "Route time", "Changes kept", "Time taken"]}
        rows={run.steps.map(({ name, after, moves, runtime_seconds }, index) => [
          `${index + 1}. ${STEP_LABELS[name] ?? name}`,
          String(after.vehicles_used),
          formatDistance(after.distance, scenario.coordinate_system),
          formatDuration(after.duration),
          moves ? `${moves.accepted} of ${moves.attempted} tried` : "",
          formatRuntime(runtime_seconds),
        ])}
      />
    </details>
  );
}
