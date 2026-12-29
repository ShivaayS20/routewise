import { useCallback, useId, useState } from "react";
import { DataTable } from "../../components/DataTable";
import { RequestStatus } from "../../components/RequestStatus";
import { comparePlans, runPlan } from "../../lib/api";
import { formatDistance, formatDuration, formatPercent, formatRuntime } from "../../lib/format";
import { useRequest } from "../../lib/useRequest";
import type { PlanComparison as Changes } from "../../types";
import { BASELINE, type PlannedResult, planLabel, STATUS_LABELS } from "./options";

interface Props {
  current: PlannedResult;
  /** Earlier plans for the same scenario, oldest first. */
  earlier: PlannedResult[];
}

const NEW_BASELINE = "baseline";

/** Compares the plan on screen with the baseline, or with any earlier plan. */
export function PlanComparison({ current, earlier }: Props) {
  const id = useId();
  const isBaseline = current.request.algorithm === BASELINE;
  const choices = [
    ...(isBaseline ? [] : [{ id: NEW_BASELINE, label: "The baseline, with the same choices" }]),
    ...earlier.map((plan, index) => ({
      id: plan.id,
      label: `Plan ${index + 1}: ${planLabel(plan)}`,
    })),
  ];
  const [chosen, setChosen] = useState(choices[0]?.id);

  const compare = useCallback(
    async (signal: AbortSignal) => {
      const known = earlier.find((plan) => plan.id === chosen);
      let other = known;
      if (!other) {
        const request = { ...current.request, algorithm: BASELINE };
        other = { ...current, ...(await runPlan(request, signal, () => undefined)), request };
      }
      return { other, changes: await comparePlans(other.id, current.id, signal) };
    },
    [current, earlier, chosen],
  );
  const { state, start } = useRequest(compare);
  const compareNow = () => {
    if (state.status !== "loading") start();
  };

  return (
    <section aria-labelledby="comparison-heading">
      <h2 id="comparison-heading">Compare plans</h2>
      {choices.length === 0 ? (
        <p>Run another method, and you can compare the two plans here.</p>
      ) : (
        <div className="compare-choice">
          <label htmlFor={id}>Compare this plan with</label>
          <select
            id={id}
            value={chosen}
            onChange={(event) => {
              setChosen(event.target.value);
            }}
          >
            {choices.map((choice) => (
              <option key={choice.id} value={choice.id}>
                {choice.label}
              </option>
            ))}
          </select>
          <button type="button" onClick={compareNow} aria-disabled={state.status === "loading"}>
            Compare
          </button>
        </div>
      )}
      {(state.status === "loading" || state.status === "error") && (
        <RequestStatus state={state} loadingText="Comparing plans…" onRetry={start} />
      )}
      {state.status === "ready" && (
        <Outcome current={current} other={state.data.other} changes={state.data.changes} />
      )}
    </section>
  );
}

interface OutcomeProps {
  current: PlannedResult;
  other: PlannedResult;
  changes: Changes;
}

function Outcome({ current, other, changes }: OutcomeProps) {
  const distance = (plan: PlannedResult) =>
    formatDistance(plan.run.objective.distance, plan.scenario.coordinate_system);
  const measures: { name: string; show: (plan: PlannedResult) => string; change?: string }[] = [
    { name: "Status", show: ({ run }) => STATUS_LABELS[run.plan.status] },
    { name: "Orders served", show: ({ run }) => String(run.objective.served_orders) },
    { name: "Vehicles used", show: ({ run }) => String(run.objective.vehicles_used) },
    { name: "Total distance", show: distance, change: describe(changes.distance_change) },
    {
      name: "Total route time",
      show: ({ run }) => formatDuration(run.objective.duration),
      change: describe(changes.duration_change),
    },
    { name: "Planning time", show: ({ run }) => formatRuntime(run.runtime_seconds) },
  ];
  return (
    <>
      <DataTable
        caption="Results of both plans"
        headings={["Measure", planLabel(other), `This plan: ${planLabel(current)}`, "Change"]}
        rows={measures.map(({ name, show, change }) => [
          name,
          show(other),
          show(current),
          change ?? "",
        ])}
      />
      {!changes.same_deliveries && (
        <p className="hint">
          The two plans deliver different orders or amounts, so no change is shown: driving less may
          only mean delivering less.
        </p>
      )}
    </>
  );
}

function describe(change: number | null): string {
  if (change === null) return "";
  const size = formatPercent(Math.abs(change));
  if (size === formatPercent(0)) return "about the same";
  return `${size} ${change < 0 ? "less" : "more"}`;
}
