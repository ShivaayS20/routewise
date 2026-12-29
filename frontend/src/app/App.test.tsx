import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, expect, it, vi } from "vitest";
import type {
  DemandForecast,
  PlanJob,
  PlanRun,
  RoadMap,
  Scenario,
  ScenarioSummary,
} from "../types";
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
  forecast: null,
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
  search: null,
  runtime_seconds: 0.002,
  load: { served_demand: 4, unserved_demand: 9, utilisation: 0.5 },
  route_summaries: [{ vehicle_id: "V1", duration: 18, waiting: 4, load: 4, utilisation: 0.5 }],
  unserved_details: [
    {
      order_id: "B",
      largest_capacity: 8,
      latest_shift_end: 60,
      earliest_arrival: 8,
      earliest_return: 18,
    },
  ],
  route_paths: null,
};

const job = (result: PlanRun | null, changes: Partial<PlanJob> = {}): PlanJob => ({
  id: "p1",
  created_at: "2026-01-01T00:00:00Z",
  request: {
    scenario_id: "two",
    algorithm: "nearest_feasible",
    objective_mode: "operational_distance",
    demand: "planned",
    search: { seed: 1, rounds: 1500 },
  },
  status: "finished",
  progress: 1,
  error: null,
  result,
  ...changes,
});
const running = (progress: number) => job(null, { status: "running", progress });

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
    "/api/plans": json(job(run)),
    "/api/plans/p1/cancel": json(running(0)),
  };
  fetchMock.mockClear();
  vi.stubGlobal("fetch", fetchMock);
});

/** The bodies of every request sent to this address. */
const sent = (path: string) =>
  fetchMock.mock.calls
    .filter(([url]) => url === path)
    .map(
      ([, init]) => JSON.parse((init?.body as string | null) ?? "{}") as Record<string, unknown>,
    );

const runPlanning = async () => {
  await userEvent.click(await screen.findByRole("button", { name: "Run planning" }));
};

it("loads the first scenario and shows a real plan", async () => {
  render(<App />);
  expect(screen.getByRole("status")).toHaveTextContent("Loading scenarios");
  expect(await screen.findByRole("heading", { name: "Two orders" })).toBeInTheDocument();
  expect(screen.getByText("Demonstration data")).toBeInTheDocument();
  expect(screen.getByRole("heading", { name: "No plan yet" })).toBeInTheDocument();

  await runPlanning();

  const metrics = await screen.findByLabelText("Plan summary");
  expect(metrics).toHaveTextContent("StatusFeasible");
  expect(metrics).toHaveTextContent("Orders served1 of 2");
  expect(metrics).toHaveTextContent("Vehicles used1 of 1");
  expect(metrics).toHaveTextContent("Total distance12 units");
  expect(metrics).toHaveTextContent("Total route time18 min");

  expect(screen.getByRole("row", { name: /^V1/ })).toHaveTextContent(
    "V114 (50% full)12 units18 min",
  );
  await userEvent.click(screen.getByRole("button", { name: "V1" }));
  expect(screen.getByLabelText("Route summary")).toHaveTextContent("Waiting4 minLoad4 of 8");
  const stops = screen.getByRole("table", { name: "Stops of vehicle V1" });
  const cells = within(stops).getAllByRole("cell");
  expect(cells.map((cell) => cell.textContent)).toEqual([
    "1",
    "A",
    "08:06",
    "08:10",
    "08:12",
    "4",
    "4",
  ]);
  expect(screen.getByText(/Demand is larger than any vehicle can carry/)).toHaveTextContent("B");

  // Choosing the vehicle again closes its details.
  await userEvent.click(screen.getByRole("button", { name: "V1" }));
  expect(screen.queryByLabelText("Route summary")).not.toBeInTheDocument();

  const [, init] = fetchMock.mock.calls.find(([url]) => url === "/api/plans") ?? [];
  expect(JSON.parse(init?.body as string)).toEqual({
    scenario_id: "two",
    algorithm: "nearest_feasible",
    objective_mode: "operational_distance",
    demand: "planned",
    vehicle_ids: ["V1"],
    search: { seed: 1, rounds: 1500 },
  });
});

it("compares a plan with the baseline and with earlier plans", async () => {
  const better: PlanRun = {
    ...run,
    plan: { ...run.plan, algorithm: "clarke_wright" },
    objective: { ...run.objective, distance: 9 },
  };
  const jobs = [job(run), job(better, { id: "p2" }), job(run, { id: "p3" })];
  replies["/api/plans"] = () => Response.json(jobs.shift());
  replies["/api/plans/compare"] = json({
    same_deliveries: true,
    distance_change: -0.25,
    duration_change: 0,
    overloaded_vehicles: [],
  });
  render(<App />);
  await runPlanning();
  expect(await screen.findByText(/Run another method, and you can compare/)).toBeInTheDocument();

  await userEvent.selectOptions(screen.getByLabelText("Method"), "clarke_wright");
  await runPlanning();
  const other = await screen.findByLabelText("Compare this plan with");
  expect(
    within(other)
      .getAllByRole("option")
      .map((option) => option.textContent),
  ).toEqual([
    "The baseline, with the same choices",
    "Plan 1: Baseline: nearest order first, shortest distance, planned orders, 1 vehicle",
  ]);
  await userEvent.click(screen.getByRole("button", { name: "Compare" }));
  const table = await screen.findByRole("table", { name: "Results of both plans" });
  expect(within(table).getByRole("row", { name: /^Total distance/ })).toHaveTextContent(
    "Total distance12 units9 units25% less",
  );
  expect(within(table).getByRole("row", { name: /^Total route/ })).toHaveTextContent(
    "about the same",
  );
  expect(sent("/api/plans").at(-1)).toMatchObject({ algorithm: "nearest_feasible" });

  // An earlier plan is not made again.
  await userEvent.selectOptions(other, "p1");
  await userEvent.click(screen.getByRole("button", { name: "Compare" }));
  await waitFor(() => {
    expect(sent("/api/plans/compare")).toEqual([
      { first_id: "p3", second_id: "p2" },
      { first_id: "p1", second_id: "p2" },
    ]);
  });
  expect(sent("/api/plans")).toHaveLength(3);
});

it("explains why no change is shown for different deliveries", async () => {
  replies["/api/plans"] = json(job({ ...run, plan: { ...run.plan, algorithm: "clarke_wright" } }));
  replies["/api/plans/compare"] = json({
    same_deliveries: false,
    distance_change: null,
    duration_change: null,
    overloaded_vehicles: [],
  });
  render(<App />);
  await userEvent.selectOptions(await screen.findByLabelText("Method"), "clarke_wright");
  await runPlanning();
  await userEvent.click(await screen.findByRole("button", { name: "Compare" }));
  expect(await screen.findByText(/deliver different orders or amounts/)).toBeInTheDocument();
});

it("offers search settings only where they matter, and checks them", async () => {
  render(<App />);
  const method = await screen.findByLabelText("Method");
  expect(screen.queryByText("Advanced settings")).not.toBeInTheDocument();
  await userEvent.selectOptions(method, "adaptive_search");
  await userEvent.click(screen.getByText("Advanced settings"));
  const rounds = screen.getByLabelText("Search rounds");
  await userEvent.clear(rounds);
  await userEvent.type(rounds, "50");
  expect(rounds).toBeInvalid();
  expect(rounds).toHaveAccessibleDescription("Enter a whole number from 100 to 5000.");
  expect(screen.getByRole("button", { name: "Run planning" })).toBeDisabled();
  await userEvent.type(rounds, "0");
  await userEvent.clear(screen.getByLabelText("Random seed"));
  await userEvent.type(screen.getByLabelText("Random seed"), "7");
  await runPlanning();
  await screen.findByLabelText("Plan summary");
  expect(sent("/api/plans")).toMatchObject([{ search: { seed: 7, rounds: 500 } }]);
});

it("shows what each step changed", async () => {
  const step = { operators: [], runtime_seconds: 0.002, before: null };
  replies["/api/plans"] = json(
    job({
      ...run,
      steps: [
        { ...step, name: "clarke_wright", after: { ...run.objective, distance: 14 }, moves: null },
        {
          ...step,
          name: "two_opt",
          after: run.objective,
          moves: { attempted: 30, accepted: 2 },
        },
      ],
    }),
  );
  render(<App />);
  await runPlanning();
  await userEvent.click(await screen.findByText("How this plan was made"));
  const table = screen.getByRole("table", { name: "The plan after each step" });
  expect(within(table).getByRole("row", { name: /^2. Reverse/ })).toHaveTextContent(
    "2. Reverse parts of routes112 units18 min2 of 30 tried2 ms",
  );
});

it("loads the benchmark results when they are opened", async () => {
  replies["/api/benchmarks"] = json({
    description: "serve everyone first.",
    methods: [
      {
        method: "OR-Tools, 30 s",
        instances: 1,
        fully_served_instances: 1,
        customers: 100,
        served_customers: 100,
        vehicles: 3,
        distance: 608.65,
        extra_vehicles: 0,
        distance_gap_percent: 3,
        distance_gap_instances: 1,
        average_seconds: 30,
      },
    ],
    instances: [
      {
        instance: "C204",
        vehicles: 3,
        distance: 671.14,
        seconds: 29.97,
        reference_vehicles: 3,
        reference_distance: 608.65,
        reference_seconds: 30,
        best_vehicles: 3,
        best_distance: 590.6,
        outcome: "worse",
      },
    ],
  });
  render(<App />);
  await screen.findByLabelText("Method");
  expect(sent("/api/benchmarks")).toHaveLength(0);
  await userEvent.click(screen.getByText("Benchmark results"));
  expect(
    await screen.findByText(/better on 0, equal on 0 and worse on 1 of 1/),
  ).toBeInTheDocument();
  expect(screen.getByRole("row", { name: /^C204/ })).toHaveTextContent(
    "C2043 / 671.1430 s3 / 608.653 / 590.60Worse",
  );
});

/** Leaflet needs the position of a click, which simulated clicks leave out. */
const clickOnMap = (element: Element | null) =>
  userEvent.pointer({
    target: element as Element,
    coords: { clientX: 5, clientY: 5 },
    keys: "[MouseLeft]",
  });

it("explains one order before planning, when delivered and when unserved", async () => {
  replies["/api/scenarios/two"] = json(delhi);
  replies["/api/road-map"] = json(roadMap);
  replies["/api/plans"] = json(job(drawnRun));
  render(<App />);
  const map = await screen.findByLabelText("Street map with routes");
  await waitFor(() => {
    expect(map.querySelectorAll(".map-order")).toHaveLength(2);
  });
  await clickOnMap(map.querySelector(".map-order"));
  expect(screen.getByRole("heading", { name: "Order A" })).toBeInTheDocument();
  expect(screen.getByLabelText("Order needs")).toHaveTextContent(
    "Demand4Service may start08:10 to 08:40Service takes2 min",
  );
  expect(screen.getByText(/Run planning to see which vehicle/)).toBeInTheDocument();

  await runPlanning();
  await screen.findByLabelText("Plan summary");
  expect(screen.queryByRole("heading", { name: "Order A" })).not.toBeInTheDocument();
  await userEvent.click(screen.getByRole("button", { name: "V1" }));
  await userEvent.click(screen.getByRole("button", { name: "A" }));
  expect(screen.getByText("Vehicle V1, stop 1 of 1")).toBeInTheDocument();
  expect(screen.getByLabelText("Planned delivery")).toHaveTextContent(
    "Arrives08:06Service starts08:10Leaves08:12Load used so far4",
  );
  expect(map.querySelector(".map-selected")).toHaveTextContent("1");

  await userEvent.click(screen.getByRole("button", { name: "B" }));
  expect(screen.getByRole("heading", { name: "Order B" })).toBeInTheDocument();
  expect(screen.getByText(/^Not served: Demand is larger/)).toHaveTextContent(
    "It needs 9, and the largest vehicle carries 8.",
  );
  expect(map.querySelector(".map-selected")).toHaveTextContent("!");
  await userEvent.click(screen.getByRole("button", { name: "Close order" }));
  expect(screen.queryByRole("heading", { name: "Order B" })).not.toBeInTheDocument();
});

it("selects a vehicle from the map, and hides and shows its route", async () => {
  replies["/api/scenarios/two"] = json(delhi);
  replies["/api/road-map"] = json(roadMap);
  replies["/api/plans"] = json(job(drawnRun));
  render(<App />);
  await runPlanning();
  const map = await screen.findByLabelText("Street map with routes");
  await waitFor(() => {
    expect(texts(map, ".map-stop")).toEqual(["1"]);
  });
  const box = await screen.findByRole("checkbox", { name: "Show V1 on the map" });
  await userEvent.click(box);
  expect(map.querySelectorAll(".map-route, .map-stop")).toHaveLength(0);
  expect(texts(map, ".map-unserved")).toEqual(["!"]);
  await userEvent.click(box);
  expect(screen.getByRole("button", { name: "Fit to routes" })).toBeEnabled();

  await clickOnMap(map.querySelector(".map-stop"));
  expect(screen.getByRole("button", { name: "V1" })).toHaveAttribute("aria-pressed", "true");
  expect(screen.getByRole("heading", { name: "Order A" })).toBeInTheDocument();
  await userEvent.click(screen.getByRole("button", { name: "Fit to V1" }));
});

it("plans with only the ticked vehicles, and resets every choice", async () => {
  const [van] = scenario.vehicles;
  replies["/api/scenarios/two"] = json({
    ...scenario,
    vehicles: [van, { ...van, id: "V2" }],
  });
  render(<App />);
  await userEvent.click(await screen.findByRole("checkbox", { name: "V2" }));
  expect(screen.getByRole("group", { name: "Vehicles available: 1 of 2" })).toBeInTheDocument();
  expect(screen.getByLabelText("Scenario summary")).toHaveTextContent("Vehicles1");
  expect(screen.getByLabelText("Scenario summary")).toHaveTextContent("Fleet capacity8");
  await userEvent.selectOptions(screen.getByLabelText("Method"), "clarke_wright");
  await runPlanning();
  expect(await screen.findByLabelText("Plan summary")).toHaveTextContent("Vehicles used1 of 1");
  expect(sent("/api/plans")).toMatchObject([{ vehicle_ids: ["V1"] }]);

  await userEvent.click(screen.getByRole("checkbox", { name: "V1" }));
  expect(screen.getByRole("button", { name: "Run planning" })).toBeDisabled();
  expect(screen.getByText(/Choose at least one vehicle/)).toBeInTheDocument();

  await userEvent.click(screen.getByRole("button", { name: "Reset" }));
  expect(screen.getByRole("group", { name: "Vehicles available: 2 of 2" })).toBeInTheDocument();
  expect(screen.getByLabelText("Method")).toHaveValue("nearest_feasible");
  expect(screen.getByRole("heading", { name: "No plan yet" })).toBeInTheDocument();
  expect(screen.getByRole("button", { name: "Run planning" })).toBeEnabled();
});

const delhi: Scenario = {
  ...scenario,
  coordinate_system: "geographic",
  depot: { id: "depot", location: { x: 77.22, y: 28.63 } },
  orders: scenario.orders.map((order, index) => ({
    ...order,
    location: { x: 77.22, y: 28.632 + index * 0.002 },
  })),
};
const roadMap: RoadMap = {
  attribution: "© OpenStreetMap contributors",
  licence_url: "https://www.openstreetmap.org/copyright",
  data_as_of: "2026-01-01T00:00:00Z",
  bounding_box: [77.2, 28.6, 77.24, 28.65],
  streets: [
    {
      kind: "primary",
      line: [
        [77.22, 28.63],
        [77.22, 28.632],
      ],
    },
    {
      kind: "residential",
      line: [
        [77.22, 28.632],
        [77.22, 28.634],
      ],
    },
    {
      kind: "residential",
      line: [
        [77.22, 28.634],
        [77.21, 28.634],
      ],
    },
  ],
};
const drawnRun: PlanRun = {
  ...run,
  route_paths: [
    {
      vehicle_id: "V1",
      legs: [
        [
          [77.22, 28.63],
          [77.22, 28.632],
        ],
        [
          [77.22, 28.632],
          [77.22, 28.63],
        ],
      ],
    },
  ],
};
const texts = (map: HTMLElement, selector: string) =>
  [...map.querySelectorAll(selector)].map((element) => element.textContent);

it("draws orders, then the planned route, using only the local service", async () => {
  replies["/api/scenarios/two"] = json(delhi);
  replies["/api/road-map"] = json(roadMap);
  replies["/api/plans"] = json(job(drawnRun));
  render(<App />);

  const map = await screen.findByLabelText("Street map with routes");
  // The map is drawn just after its container appears.
  await waitFor(() => {
    expect(map.querySelectorAll(".map-street")).toHaveLength(2);
  });
  expect(map.querySelectorAll(".map-order")).toHaveLength(2);
  expect(texts(map, ".map-depot")).toEqual(["D"]);
  expect(map.querySelectorAll(".map-route")).toHaveLength(0);

  await runPlanning();
  await screen.findByLabelText("Plan summary");
  await waitFor(() => {
    expect(map.querySelectorAll(".map-route")).toHaveLength(1);
  });
  expect(texts(map, ".map-stop")).toEqual(["1"]);
  expect(texts(map, ".map-unserved")).toEqual(["!"]);
  expect(map.querySelectorAll(".map-order")).toHaveLength(0);
  const legend = screen.getByLabelText("Map legend");
  expect(legend).toHaveTextContent("V1");
  expect(legend).toHaveTextContent("Unserved order");

  expect(map.querySelectorAll("img")).toHaveLength(0);
  expect(fetchMock.mock.calls.every(([url]) => url.startsWith("/api/"))).toBe(true);
});

it("still plans when the map cannot be loaded", async () => {
  replies["/api/scenarios/two"] = json(delhi);
  replies["/api/road-map"] = json({ detail: "No map." }, 500);
  replies["/api/plans"] = json(job(drawnRun));
  render(<App />);
  expect(await screen.findByRole("alert")).toHaveTextContent("No map.");
  await runPlanning();
  expect(await screen.findByLabelText("Plan summary")).toBeInTheDocument();

  replies["/api/road-map"] = json(roadMap);
  await userEvent.click(screen.getByRole("button", { name: "Try again" }));
  const map = await screen.findByLabelText("Street map with routes");
  await waitFor(() => {
    expect(texts(map, ".map-stop")).toEqual(["1"]);
  });
});

it("credits the map data and shows kilometres only for scenarios on real roads", async () => {
  replies["/api/scenarios/other"] = json({ ...delhi, id: "other", name: "Other" });
  replies["/api/road-map"] = json(roadMap);
  render(<App />);
  expect(await screen.findByRole("heading", { name: "Two orders" })).toBeInTheDocument();
  expect(screen.queryByText(/OpenStreetMap/)).not.toBeInTheDocument();

  await userEvent.selectOptions(screen.getByLabelText("Scenario"), "other");
  await screen.findByLabelText("Street map with routes");
  const credits = screen.getAllByRole("link", { name: "© OpenStreetMap contributors" });
  expect(credits.map((credit) => credit.getAttribute("href"))).toEqual([
    "https://www.openstreetmap.org/copyright",
    "https://www.openstreetmap.org/copyright",
  ]);
  expect(screen.getByText(/not live traffic/)).toBeInTheDocument();
  await runPlanning();
  expect(await screen.findByLabelText("Plan summary")).toHaveTextContent("Total distance12 km");
});

it("plans with forecast demand beside the planned orders", async () => {
  const forecast: DemandForecast = {
    day: "2026-12-14",
    method: "Same weekday, last 8 weeks",
    test_wape: 0.096,
    zones: [{ zone: "north_east", planned: 13, forecast: 17 }],
    order_demand: { A: 6, B: 11 },
  };
  const expected: PlanRun = {
    ...run,
    objective: { ...run.objective, distance: 15 },
    load: { served_demand: 6, unserved_demand: 11, utilisation: 0.75 },
  };
  replies["/api/scenarios/two"] = json({ ...scenario, forecast });
  const jobs = [job(run), job(expected, { id: "p2" }), job(run)];
  replies["/api/plans"] = () => Response.json(jobs.shift());
  replies["/api/plans/compare"] = json({
    same_deliveries: false,
    distance_change: null,
    duration_change: null,
    overloaded_vehicles: ["V1"],
  });
  render(<App />);
  expect(await screen.findByLabelText("Scenario summary")).toHaveTextContent("Total demand13");
  await userEvent.selectOptions(screen.getByLabelText("Demand"), "forecast");
  expect(screen.getByLabelText("Demand")).toHaveDisplayValue("Forecast for 14 December 2026");
  expect(screen.getByLabelText("Demand")).toHaveAccessibleDescription(/invented.*9\.6%/);
  expect(screen.getByLabelText("Scenario summary")).toHaveTextContent("Total demand17");
  await runPlanning();

  const table = await screen.findByRole("table", { name: "Plans made for each demand" });
  const row = (name: RegExp) => within(table).getByRole("row", { name });
  expect(row(/^Unserved demand/)).toHaveTextContent("Unserved demand911");
  expect(row(/^Vehicle space/)).toHaveTextContent("Vehicle space used50%75%");
  expect(screen.getByText(/1 of the 1 routes.*would be too full \(V1\)/)).toBeInTheDocument();
  expect(screen.getByRole("table", { name: "Demand by area" })).toHaveTextContent("North-east1317");
  expect(screen.getByLabelText("Plan summary")).toHaveTextContent("Total distance15 units");
  expect(screen.getByRole("link", { name: /CSV/ })).toHaveAttribute(
    "href",
    "/api/plans/p2/export?format=csv",
  );
  expect(sent("/api/plans").map(({ demand }) => demand)).toEqual(["planned", "forecast"]);
  expect(sent("/api/plans/compare")).toEqual([{ first_id: "p1", second_id: "p2" }]);

  await userEvent.selectOptions(screen.getByLabelText("Demand"), "planned");
  await runPlanning();
  expect(await screen.findByLabelText("Plan summary")).toHaveTextContent("Total distance12 units");
  expect(screen.queryByRole("heading", { name: "Effect of the forecast" })).not.toBeInTheDocument();
});

it("offers forecast demand only when there is a forecast", async () => {
  render(<App />);
  expect(await screen.findByLabelText("Method")).toBeInTheDocument();
  expect(screen.queryByLabelText("Demand")).not.toBeInTheDocument();
});

it("plans with the chosen method and goal, and labels the result with the method used", async () => {
  replies["/api/plans"] = json(job({ ...run, plan: { ...run.plan, algorithm: "clarke_wright" } }));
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

it("ignores the button while planning", async () => {
  let finish: (response: Response) => void = () => undefined;
  replies["/api/plans"] = () => new Promise((resolve) => (finish = resolve));
  render(<App />);
  await runPlanning();

  // The button keeps the keyboard focus, but pressing it again does nothing.
  const button = screen.getByRole("button", { name: "Run planning" });
  expect(button).toHaveAttribute("aria-disabled", "true");
  expect(button).toHaveFocus();
  await userEvent.click(button);
  expect(sent("/api/plans")).toHaveLength(1);
  expect(screen.getByRole("status")).toHaveTextContent("Planning routes");

  finish(Response.json(job(run)));
  expect(await screen.findByRole("heading", { name: "Plan" })).toBeInTheDocument();
  expect(button).toHaveAttribute("aria-disabled", "false");
});

it("follows a long run until it is finished, then offers downloads", async () => {
  replies["/api/plans"] = json(job(null, { status: "queued", progress: 0 }));
  replies["/api/plans/p1"] = json(running(0.4));
  render(<App />);
  await runPlanning();
  const bar = screen.getByRole("progressbar", { name: "Planning progress" });
  await waitFor(() => {
    expect(bar).toHaveAttribute("value", "0.4");
  });
  replies["/api/plans/p1"] = json(job(run));
  expect(await screen.findByLabelText("Plan summary")).toBeInTheDocument();
  expect(screen.queryByRole("progressbar")).not.toBeInTheDocument();
  for (const [name, format] of [
    [/CSV/, "csv"],
    [/JSON/, "json"],
  ] as const) {
    const link = screen.getByRole("link", { name });
    expect(link).toHaveAttribute("href", `/api/plans/p1/export?format=${format}`);
    expect(link).toHaveAttribute("download");
  }
});

it.each<[string, () => Promise<void>]>([
  ["Cancel is pressed", () => userEvent.click(screen.getByRole("button", { name: "Cancel" }))],
  [
    "the scenario changes",
    () => userEvent.selectOptions(screen.getByLabelText("Scenario"), "other"),
  ],
])("stops the run on the server when %s", async (_, act) => {
  replies["/api/plans"] = json(running(0));
  replies["/api/plans/p1"] = json(running(0.4));
  render(<App />);
  await runPlanning();
  await waitFor(() => {
    expect(fetchMock.mock.calls.some(([url]) => url === "/api/plans/p1")).toBe(true);
  });
  await act();
  await waitFor(() => {
    expect(fetchMock.mock.calls.filter(([url]) => url.endsWith("/cancel"))).toHaveLength(1);
  });
  expect(await screen.findByRole("button", { name: "Run planning" })).toBeEnabled();
  expect(screen.queryByRole("progressbar")).not.toBeInTheDocument();
  expect(screen.queryByRole("alert")).not.toBeInTheDocument();
});

it("shows the server's explanation when planning fails, then recovers", async () => {
  replies["/api/plans"] = json(
    job(null, { status: "failed", error: "The plan failed validation." }),
  );
  render(<App />);
  await runPlanning();
  expect(await screen.findByRole("alert")).toHaveTextContent("The plan failed validation.");

  replies["/api/plans"] = json(job(run));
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
  replies["/api/plans"] = json(
    job({
      ...run,
      route_summaries: [],
      plan: { ...run.plan, status: "no_feasible_solution", routes: [] },
    }),
  );
  render(<App />);
  await runPlanning();
  expect(await screen.findByText("No feasible solution")).toBeInTheDocument();
  expect(screen.queryByRole("table", { name: "Vehicles" })).not.toBeInTheDocument();
});

it("clears the old plan when the scenario changes", async () => {
  render(<App />);
  await runPlanning();
  await screen.findByRole("heading", { name: "Plan" });

  await userEvent.selectOptions(screen.getByLabelText("Scenario"), "other");
  expect(await screen.findByRole("heading", { name: "Other" })).toBeInTheDocument();
  expect(screen.queryByRole("heading", { name: "Plan" })).not.toBeInTheDocument();
});
