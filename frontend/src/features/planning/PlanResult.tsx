import { Metrics } from "../../components/Metrics";
import { exportUrl, type FinishedPlan } from "../../lib/api";
import {
  formatDistance,
  formatDuration,
  formatNumber,
  formatRuntime,
  formatTime,
} from "../../lib/format";
import type { PlanStatus, Route, Scenario, UnservedOrder, UnservedReason } from "../../types";
import { methodLabel } from "./options";

interface Props {
  scenario: Scenario;
  plan: FinishedPlan;
}

const STATUS_LABELS: Record<PlanStatus, string> = {
  optimal: "Proven optimal",
  feasible: "Feasible",
  best_known: "Matches best known",
  time_limit_reached: "Feasible, time limit reached",
  no_feasible_solution: "No feasible solution",
};

const REASON_LABELS: Record<UnservedReason, string> = {
  capacity: "Demand is larger than any vehicle can carry",
  time_window: "No vehicle can arrive before the time window closes",
  shift: "No vehicle can serve it and return before its shift ends",
  unreachable: "No road path connects it to the depot",
  invalid_coordinate: "Its location is not near any road on the map",
  no_feasible_insertion: "No room was left in the planned routes",
};

export function PlanResult({ scenario, plan: { id, run } }: Props) {
  const { plan, objective } = run;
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
          {
            name: "Vehicles used",
            value: `${objective.vehicles_used} of ${scenario.vehicles.length}`,
          },
          {
            name: "Total distance",
            value: formatDistance(objective.distance, scenario.coordinate_system),
          },
          { name: "Total route time", value: formatDuration(objective.duration) },
          { name: "Planning time", value: formatRuntime(run.runtime_seconds) },
        ]}
      />
      <p className="downloads">
        Download:{" "}
        <a href={exportUrl(id, "csv")} download>
          CSV for spreadsheets
        </a>{" "}
        <a href={exportUrl(id, "json")} download>
          JSON with full details
        </a>
      </p>
      {plan.unserved.length > 0 && <UnservedOrders orders={plan.unserved} />}
      {plan.routes.map((route) => (
        <RouteTable key={route.vehicle_id} route={route} scenario={scenario} />
      ))}
    </section>
  );
}

function UnservedOrders({ orders }: { orders: UnservedOrder[] }) {
  return (
    <div className="warning">
      <h3>Unserved orders</h3>
      <ul>
        {orders.map(({ order_id, reason }) => (
          <li key={order_id}>
            <strong>{order_id}</strong>: {REASON_LABELS[reason]}
          </li>
        ))}
      </ul>
    </div>
  );
}

function RouteTable({ route, scenario }: { route: Route; scenario: Scenario }) {
  const time = (minutes: number) => formatTime(minutes, scenario.starts_at);
  const capacity = scenario.vehicles.find(({ id }) => id === route.vehicle_id)?.capacity;
  return (
    <table>
      <caption>
        <strong>Vehicle {route.vehicle_id}</strong>:{" "}
        {formatDistance(route.distance, scenario.coordinate_system)}, leaves the depot at{" "}
        {time(route.depot_departure)}, returns at {time(route.depot_return)}
      </caption>
      <thead>
        <tr>
          <th scope="col">Stop</th>
          <th scope="col">Order</th>
          <th scope="col">Arrives</th>
          <th scope="col">Service starts</th>
          <th scope="col">Leaves</th>
          <th scope="col">Load used</th>
        </tr>
      </thead>
      <tbody>
        {route.stops.map((stop, index) => (
          <tr key={stop.order_id}>
            <td>{index + 1}</td>
            <td>{stop.order_id}</td>
            <td>{time(stop.arrival)}</td>
            <td>{time(stop.service_start)}</td>
            <td>{time(stop.departure)}</td>
            <td>
              {formatNumber(stop.cumulative_load)}
              {capacity !== undefined && ` of ${formatNumber(capacity)}`}
            </td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}
