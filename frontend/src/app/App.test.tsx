import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, expect, it, vi } from "vitest";
import type { PlanRun, Scenario, ScenarioSummary } from "../types";
import { App } from "./App";

const scenario: Scenario = {
  id: "two",
  name: "Two orders",
  description: "One order fits.",
  is_demonstration_data: true,
  coordinate_system: "planar",
  starts_at: "08:00:00",
  depot: { id: "depot", location: { x: 0, y: 0 } },
  vehicles: [{ id: "V1", capacity: 8, shift_start: 0, shift_end: 60 }],
  orders: [
    {
      id: "A",
      location: { x: 6, y: 0 },
      demand: 4,
      window_start: 10,
      window_end: 40,
      service_duration: 2,
    },
    {
      id: "B",
      location: { x: 0, y: 8 },
      demand: 9,
      window_start: 0,
      window_end: 40,
      service_duration: 2,
    },
  ],
};

const summary = (id: string, name: string): ScenarioSummary => ({
  id,
  name,
  description: "",
  is_demonstration_data: true,
  order_count: 2,
  vehicle_count: 1,
});

const run: PlanRun = {
  plan: {
    scenario_id: "two",
    algorithm: "nearest_feasible",
    objective_mode: "operational_distance",
    status: "feasible",
    routes: [
      {
        vehicle_id: "V1",
        depot_departure: 0,
        stops: [
          { order_id: "A", arrival: 6, service_start: 10, departure: 12, cumulative_load: 4 },
        ],
        depot_return: 18,
        distance: 12,
      },
    ],
    unserved: [{ order_id: "B", reason: "capacity" }],
  },
  objective: { served_orders: 1, unserved_orders: 1, vehicles_used: 1, distance: 12, duration: 18 },
  steps: [],
  seed: null,
  runtime_seconds: 0.002,
};

type Reply = () => Response | Promise<Response>;
const json =
  (body: unknown, status = 200): Reply =>
  () =>
    Response.json(body, { status });

let replies: Record<string, Reply>;
const fetchMock = vi.fn<(url: string, init?: RequestInit) => Promise<Response>>((url) => {
  const reply = replies[url];
  return reply ? Promise.resolve().then(reply) : Promise.reject(new Error(`unexpected ${url}`));
});

beforeEach(() => {
  replies = {
    "/api/scenarios": json([summary("two", "Two orders"), summary("other", "Other")]),
    "/api/scenarios/two": json(scenario),
    "/api/scenarios/other": json({ ...scenario, id: "other", name: "Other" }),
    "/api/plans": json(run),
  };
  fetchMock.mockClear();
  vi.stubGlobal("fetch", fetchMock);
});

const runPlanning = async () => {
  await userEvent.click(await screen.findByRole("button", { name: "Run planning" }));
};

it("loads the first scenario and shows a real plan", async () => {
  render(<App />);
  expect(screen.getByRole("status")).toHaveTextContent("Loading scenarios");
  expect(await screen.findByRole("heading", { name: "Two orders" })).toBeInTheDocument();
  expect(screen.getByText("Demonstration data")).toBeInTheDocument();
  expect(screen.queryByRole("heading", { name: "Plan" })).not.toBeInTheDocument();

  await runPlanning();

  const metrics = await screen.findByLabelText("Plan summary");
  expect(metrics).toHaveTextContent("StatusFeasible");
  expect(metrics).toHaveTextContent("Orders served1 of 2");
  expect(metrics).toHaveTextContent("Vehicles used1 of 1");
  expect(metrics).toHaveTextContent("Total distance12 units");
  expect(metrics).toHaveTextContent("Total route time18 min");

  const cells = within(screen.getByRole("table")).getAllByRole("cell");
  expect(cells.map((cell) => cell.textContent)).toEqual([
    "1",
    "A",
    "08:06",
    "08:10",
    "08:12",
    "4 of 8",
  ]);
  expect(screen.getByText(/Demand is larger than any vehicle can carry/)).toHaveTextContent("B");

  const [, init] = fetchMock.mock.calls.find(([url]) => url === "/api/plans") ?? [];
  expect(JSON.parse(init?.body as string)).toEqual({
    scenario_id: "two",
    algorithm: "nearest_feasible",
    objective_mode: "operational_distance",
  });
});

it("credits the map data and shows kilometres only for scenarios on real roads", async () => {
  replies["/api/scenarios/other"] = json({
    ...scenario,
    id: "other",
    name: "Other",
    coordinate_system: "geographic",
  });
  render(<App />);
  expect(await screen.findByRole("heading", { name: "Two orders" })).toBeInTheDocument();
  expect(screen.queryByText(/OpenStreetMap/)).not.toBeInTheDocument();

  await userEvent.selectOptions(screen.getByLabelText("Scenario"), "other");
  expect(await screen.findByRole("link", { name: "© OpenStreetMap contributors" })).toHaveAttribute(
    "href",
    "https://www.openstreetmap.org/copyright",
  );
  expect(screen.getByText(/not live traffic/)).toBeInTheDocument();
  await runPlanning();
  expect(await screen.findByLabelText("Plan summary")).toHaveTextContent("Total distance12 km");
});

it("plans with the chosen method and goal, and labels the result with the method used", async () => {
  replies["/api/plans"] = json({ ...run, plan: { ...run.plan, algorithm: "clarke_wright" } });
  render(<App />);
  await userEvent.selectOptions(await screen.findByLabelText("Method"), "clarke_wright");
  await userEvent.selectOptions(screen.getByLabelText("Goal"), "operational_duration");
  expect(screen.getByLabelText("Method")).toHaveAccessibleDescription(/one trip per order/);
  await runPlanning();
  expect(await screen.findByText("Method: Clarke–Wright savings")).toBeInTheDocument();

  const [, init] = fetchMock.mock.calls.find(([url]) => url === "/api/plans") ?? [];
  expect(JSON.parse(init?.body as string)).toMatchObject({
    algorithm: "clarke_wright",
    objective_mode: "operational_duration",
  });

  // Changing a choice does not relabel the plan already on screen.
  await userEvent.selectOptions(screen.getByLabelText("Method"), "nearest_feasible");
  expect(screen.getByText("Method: Clarke–Wright savings")).toBeInTheDocument();
});

it("disables the button while planning", async () => {
  let finish: (response: Response) => void = () => undefined;
  replies["/api/plans"] = () => new Promise((resolve) => (finish = resolve));
  render(<App />);
  await runPlanning();

  expect(screen.getByRole("button", { name: "Run planning" })).toBeDisabled();
  expect(screen.getByRole("status")).toHaveTextContent("Planning routes");

  finish(Response.json(run));
  expect(await screen.findByRole("heading", { name: "Plan" })).toBeInTheDocument();
  expect(screen.getByRole("button", { name: "Run planning" })).toBeEnabled();
});

it("shows the server's explanation when planning fails, then recovers", async () => {
  replies["/api/plans"] = json({ detail: "The plan failed validation." }, 500);
  render(<App />);
  await runPlanning();
  expect(await screen.findByRole("alert")).toHaveTextContent("The plan failed validation.");

  replies["/api/plans"] = json(run);
  await userEvent.click(screen.getByRole("button", { name: "Try again" }));
  expect(await screen.findByRole("heading", { name: "Plan" })).toBeInTheDocument();
  expect(screen.queryByRole("alert")).not.toBeInTheDocument();
});

it.each<[string, Reply, string]>([
  [
    "the service cannot be reached",
    () => Promise.reject(new TypeError("Failed to fetch")),
    "Cannot reach the planning service",
  ],
  [
    "a proxy answers without JSON",
    () => new Response("", { status: 502 }),
    "unavailable (HTTP 502)",
  ],
])("explains when %s", async (_, reply, message) => {
  replies["/api/scenarios"] = reply;
  render(<App />);
  expect(await screen.findByRole("alert")).toHaveTextContent(message);
});

it("says so when there are no scenarios", async () => {
  replies["/api/scenarios"] = json([]);
  render(<App />);
  expect(await screen.findByText("No scenarios are available.")).toBeInTheDocument();
});

it("reports a plan without any routes", async () => {
  replies["/api/plans"] = json({
    ...run,
    plan: { ...run.plan, status: "no_feasible_solution", routes: [] },
  });
  render(<App />);
  await runPlanning();
  expect(await screen.findByText("No feasible solution")).toBeInTheDocument();
  expect(screen.queryByRole("table")).not.toBeInTheDocument();
});

it("clears the old plan when the scenario changes", async () => {
  render(<App />);
  await runPlanning();
  await screen.findByRole("heading", { name: "Plan" });

  await userEvent.selectOptions(screen.getByLabelText("Scenario"), "other");
  expect(await screen.findByRole("heading", { name: "Other" })).toBeInTheDocument();
  expect(screen.queryByRole("heading", { name: "Plan" })).not.toBeInTheDocument();
});
