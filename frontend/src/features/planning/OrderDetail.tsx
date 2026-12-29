import { Metrics } from "../../components/Metrics";
import { formatDuration, formatNumber, formatTime } from "../../lib/format";
import type { PlanRun, Scenario } from "../../types";
import { REASON_LABELS } from "./options";

interface Props {
  scenario: Scenario;
  run: PlanRun | null;
  orderId: string;
  onClose: () => void;
}

/** Shows what one order needs and, once planned, when and how it is delivered. */
export function OrderDetail({ scenario, run, orderId, onClose }: Props) {
  const order = scenario.orders.find(({ id }) => id === orderId);
  if (!order) return null;
  const time = (minutes: number) => formatTime(minutes, scenario.starts_at);
  const route = run?.plan.routes.find(({ stops }) =>
    stops.some(({ order_id }) => order_id === orderId),
  );
  const position = route?.stops.findIndex(({ order_id }) => order_id === orderId) ?? -1;
  const stop = route?.stops[position];
  const unserved = run?.plan.unserved.find(({ order_id }) => order_id === orderId);

  const needs = [
    { name: "Demand", value: formatNumber(order.demand) },
    {
      name: "Service may start",
      value: `${time(order.window_start)} to ${time(order.window_end)}`,
    },
    { name: "Service takes", value: formatDuration(order.service_duration) },
  ];
  return (
    <section aria-labelledby="order-heading">
      <div className="title-row">
        <h2 id="order-heading">Order {orderId}</h2>
        <button type="button" onClick={onClose}>
          Close order
        </button>
      </div>
      <Metrics label="Order needs" items={needs} />
      {route && stop && (
        <>
          <p>
            Vehicle {route.vehicle_id}, stop {position + 1} of {route.stops.length}
          </p>
          <Metrics
            label="Planned delivery"
            items={[
              { name: "Arrives", value: time(stop.arrival) },
              { name: "Service starts", value: time(stop.service_start) },
              { name: "Leaves", value: time(stop.departure) },
              { name: "Load used so far", value: formatNumber(stop.cumulative_load) },
            ]}
          />
        </>
      )}
      {unserved && <p className="warning">Not served: {REASON_LABELS[unserved.reason]}.</p>}
      {!run && <p className="hint">Run planning to see which vehicle delivers it.</p>}
    </section>
  );
}
