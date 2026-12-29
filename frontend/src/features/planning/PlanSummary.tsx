import { Metrics } from "../../components/Metrics";
import { exportUrl } from "../../lib/api";
import {
  formatDistance,
  formatDuration,
  formatNumber,
  formatPercent,
  formatRuntime,
} from "../../lib/format";
import type { PlanStatus, UnservedOrder } from "../../types";
import { methodLabel, type PlannedResult, REASON_LABELS } from "./options";
import type { Select } from "./selection";

const STATUS_LABELS: Record<PlanStatus, string> = {
  optimal: "Proven optimal",
  feasible: "Feasible",
  best_known: "Matches best known",
  time_limit_reached: "Feasible, time limit reached",
  no_feasible_solution: "No feasible solution",
};

/** Explains the statuses that need it. The planner checks every plan before returning it. */
const STATUS_NOTES: Partial<Record<PlanStatus, string>> = {
  feasible:
    "Feasible means every route was checked against vehicle capacity, time windows and shifts. " +
    "It does not mean that no better plan exists.",
  no_feasible_solution: "None of the orders could be put on a route with these vehicles.",
};

export function PlanSummary({ result, onSelect }: { result: PlannedResult; onSelect: Select }) {
  const { id, run, scenario, fleetSize } = result;
  const { plan, objective, load } = run;
  const orderCount = objective.served_orders + objective.unserved_orders;
  return (
    <section aria-labelledby="plan-heading">
      <h2 id="plan-heading">Plan</h2>
      <p>Method: {methodLabel(plan.algorithm)}</p>
      <Metrics
        label="Plan summary"
        items={[
          { name: "Status", value: STATUS_LABELS[plan.status] },
          { name: "Orders served", value: `${objective.served_orders} of ${orderCount}` },
          { name: "Vehicles used", value: `${objective.vehicles_used} of ${fleetSize}` },
          {
            name: "Total distance",
            value: formatDistance(objective.distance, scenario.coordinate_system),
          },
          { name: "Total route time", value: formatDuration(objective.duration) },
          { name: "Vehicle space used", value: formatPercent(load.utilisation) },
          { name: "Planning time", value: formatRuntime(run.runtime_seconds) },
        ]}
      />
      {STATUS_NOTES[plan.status] && <p className="hint">{STATUS_NOTES[plan.status]}</p>}
      {plan.unserved.length > 0 && (
        <UnservedOrders
          orders={plan.unserved}
          demand={formatNumber(load.unserved_demand)}
          onSelect={onSelect}
        />
      )}
      <p className="downloads">
        Download:{" "}
        <a href={exportUrl(id, "csv")} download>
          CSV for spreadsheets
        </a>{" "}
        <a href={exportUrl(id, "json")} download>
          JSON with full details
        </a>
      </p>
    </section>
  );
}

interface UnservedProps {
  orders: UnservedOrder[];
  demand: string;
  onSelect: Select;
}

function UnservedOrders({ orders, demand, onSelect }: UnservedProps) {
  return (
    <div className="warning">
      <h3>Unserved orders</h3>
      <p>
        {orders.length === 1 ? "1 order is" : `${orders.length} orders are`} not on any route.
        Demand left behind: {demand}.
      </p>
      <ul>
        {orders.map(({ order_id, reason }) => (
          <li key={order_id}>
            <button
              type="button"
              className="link"
              onClick={() => {
                onSelect({ vehicleId: null, orderId: order_id });
              }}
            >
              {order_id}
            </button>
            : {REASON_LABELS[reason]}
          </li>
        ))}
      </ul>
    </div>
  );
}
