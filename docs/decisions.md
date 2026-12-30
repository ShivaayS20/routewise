# Design decisions

This file records the rules RouteWise follows and why. Rules marked *(planned)* are not implemented
yet.

## Problem

RouteWise solves the capacitated vehicle routing problem with time windows (CVRPTW): one depot,
a limited fleet, and orders with a demand, a service duration and a time window. An order is
served once by one vehicle, or reported as unserved with a reason.

CVRPTW is the smallest standard model that covers a dispatcher's real limits, and it has public
benchmarks. It is NP-hard, so RouteWise uses heuristics and never calls their results optimal.

## Time

- Times are decimal minutes from the scenario start. Solomon instances keep their own time units.
- A scenario's `starts_at` clock time is used only to display times.
- Solvers send a vehicle out at its shift start. It may arrive early at a stop and wait. The plan
  validator also accepts a later departure.
- A time window limits when service **starts**; service may finish after the window closes.
- `service_start = max(arrival, window_start)` and `departure = service_start + service_duration`.
- A vehicle must be back at the depot by its shift end. Shifts also represent the depot's hours.
- Feasibility comparisons allow a tolerance of 1e-6 for floating-point error.

Leaving at shift start means route duration includes any wait before the first stop.

## Objectives

The modes are compared as ordered tuples, never as one weighted sum.

| Mode | Order of priority |
| --- | --- |
| `vehicles_then_distance` (Solomon) | all orders served, then fewest vehicles, then shortest distance |
| `operational_distance` | most orders served, then shortest distance |
| `operational_duration` | most orders served, then shortest total route time |

A plan stores no objective value. It is always measured from the plan's routes, so the two cannot
disagree. Route time runs from leaving the depot to returning, so it includes waiting and service.

Solomon solutions must serve every customer. Gaps to published results apply only to that mode.

## Baseline

The baseline fills vehicles in listed order. Each vehicle always drives to the nearest order it can
still serve and get back from in time. Equal distances are settled by order ID. It ignores waiting
time and never revises a choice, which makes it easy to explain and a fair starting point.

On the tiny scenario it gives depot → A → B → depot and depot → C → depot, 40 units in total. The
best plan is 36.

## Clarke–Wright savings

- Each order starts as its own route. Route ends are joined in order of saving, largest first, and
  equal savings are settled by order ID.
- The saving uses distance, or travel time when the goal is route time.
- Joins never reverse a route, since that could break its time windows. Every join is checked
  against capacity, time windows, service times, shifts and depot return.
- With a mixed fleet, a joined route must fit at least one kind of vehicle.
- Joins that save nothing are made only in Solomon mode or while there are more routes than
  vehicles, because then removing a route is worth it.
- **More routes than vehicles:** surplus routes are eliminated first, whatever the goal. Routes with
  the most orders then get vehicles first, each taking the smallest that fits. Orders left over are
  inserted where they add least, hardest to place first. Any that still do not fit are reported as
  unserved.

This is a heuristic. On some small mixed-fleet scenarios it does worse than the baseline.

## Vehicle elimination

- Routes are tried with the fewest orders first, then the shortest, then by vehicle ID.
- All orders of a route must fit into the other routes, hardest to place first, each where it adds
  least. The result must also pass the plan validator. Otherwise nothing changes and the next route
  is tried. The search starts again after every success.
- In Solomon mode an elimination is accepted even if distance grows. In the operational modes the
  number of vehicles is not part of the goal, so it must lower the cost.

This finds good plans, not a proven minimum number of vehicles.

## 2-opt

Each route repeatedly takes the feasible segment reversal that lowers its cost most, until none
helps. Stops stay on their vehicle, so 2-opt cannot change the vehicle count or orders served.

## Relocate and Or-opt

- Relocate moves one order; Or-opt moves two or three consecutive orders in the same sequence. Both
  work within and between routes and always apply the best move found.
- In Solomon mode, a move that empties a vehicle beats any distance saving. In the operational modes,
  a move may start using an idle vehicle if that lowers the cost.
- The orders left behind must form a feasible route by themselves, even for moves within a route.
- Hopeless moves are skipped without rebuilding the schedule. For each stop, the search knows the
  latest service start that keeps the rest of the route on time. Every accepted move is still
  rebuilt in full, and tests compare the result with a plain search that rebuilds everything.

## Full improvement

Elimination, 2-opt, relocate and Or-opt run in turn, repeating until none of them finds anything.
Each accepted move improves the goal, so this always ends.

## Adaptive search

Adaptive large neighbourhood search starts from the full improvement plan. Each round removes some
orders, puts them back, and decides whether to continue from the result. The full improvement steps
then run once more.

- **Removing:** random orders, orders whose removal saves the most, or orders close to each other in
  place and time.
- **Putting back:** the cheapest insertion first, or first the order that would lose most by not
  getting its best vehicles (regret over three choices).
- **Choosing between them:** each operator's chance follows its weight. Every 100 rounds the weight
  moves towards what the operator earned: 10 for a new best plan, 4 for a better one and 2 for an
  accepted worse one. Weights never fall below 0.1.
- **Accepting worse plans:** simulated annealing. At first a plan 2% worse is accepted half the time,
  falling to 0.05% at the end. The best plan is kept separately and is what the search returns.
- **Fewer vehicles:** when that is the goal, the smallest route is dropped and up to 1,000 rounds try
  to fit its orders elsewhere. This repeats until it fails. Then 1,500 rounds reduce the cost.
- **Repeatable:** the seed and a fixed number of rounds decide everything, so a slow computer gives
  the same plan as a fast one. Each result records its seed, settings, and operator use and weights.
- **Speed:** each insertion is priced in constant time from saved schedule data. Tests compare these
  prices with rebuilding the whole route, and finished routes are built and validated as usual.

The settings were chosen on 12 Solomon instances that are not in the benchmark report, so the
reported results are not tuned to themselves. The report runs seeds 1, 2 and 3 and uses seed 1, the
application's own, in its main tables.

## Step records

The planner validates and measures the plan after every step. Each run lists its steps with the
objective before and after, moves attempted and accepted, and runtime.

## Road travel

- Roads are one-way connections, so travel can differ by direction.
- The path between two places is the **fastest** one, with ties settled by distance. The distance
  reported is the distance along that path, so it is not always the shortest possible.
- Dijkstra's algorithm runs once from each depot or order location and stops when it has reached
  the others. Results are kept for those locations only, so memory grows with the square of the
  number of orders, not with the size of the road network.
- Costs are prepared when the API starts, so solver runtimes never include them.
- A place outside the network is an error. A missing path makes an order `unreachable`.

- Scenarios with real coordinates always use the bundled road map. Only planar scenarios use
  straight lines.

### Central Delhi road map

- `backend/data/road_maps/central_delhi.json` covers 77.194–77.244° E and 28.610–28.654° N, about
  5 km around Connaught Place: 2,776 junctions and 6,587 one-way roads.
- **Source:** © [OpenStreetMap contributors](https://www.openstreetmap.org/copyright), under the Open
  Database License. Downloaded on 27 December 2026 with OSMnx through the Overpass service. The file
  records the exact times. The application never downloads map data itself.
- **Included:** streets open to cars, in the largest area where every junction can reach every
  other. Streets marked as closed to the public, bus roads and service roads are left out.
- **Speeds are assumptions**, because only about 2% of the streets have a speed limit in the data.
  They are averages in km/h that allow for junctions: primary 35, secondary 30, tertiary 25,
  residential and unclassified 20, living streets 10. A lower signposted limit is used instead.
  There is no traffic data, and turn restrictions are ignored.
- **Matching locations:** each place moves to its nearest junction, up to 200 m away. That short
  distance is not added to the route. An order further away is reported as unserved with
  `invalid_coordinate`. A depot further away stops the API from starting.

To download the map again, from `backend`:

```powershell
.venv\Scripts\python -m pip install -e ".[maps]"
.venv\Scripts\python -m app.routing.osm_import
```

This replaces the file with today's data, so distances may change.

### Drawing routes

- The API returns the streets behind each planned route, taken from the same paths that gave the
  distances. The browser only draws them and never works out a route or a cost.
- Before a plan is returned, each route's streets must join up, reach every stop and add up to the
  planned distance. Otherwise the request fails.
- Each stop is drawn at its own location, with a dashed line to the junction the vehicle drives to.
- The map uses Leaflet and only the bundled streets. It loads no map images from the internet.

### Main demonstration scenario

`central_delhi.json` has 60 invented orders, eight vans that carry 80 units each, and a five-hour
shift. The orders lie on random streets in the road map, drawn with a fixed seed. To rebuild the same
file after changing its settings, run this from `backend`:

```powershell
.venv\Scripts\python -m app.demo_scenario
```

## Input errors and unserved orders

Malformed input, such as duplicate IDs, negative demand or a window that closes before it opens,
is rejected with every problem listed. A well-formed order that no vehicle can serve is accepted
and reported as unserved, because that is a planning result.

An unserved order's reason comes from trying it alone on each vehicle. If some vehicle could serve
it alone, the reason is `no_feasible_insertion`: the finished routes had no room for it. Otherwise
the reason names the limit: `capacity`, `time_window`, `shift`, `unreachable` or
`invalid_coordinate`. If vehicles fail
for different reasons, a time or path limit is reported ahead of capacity.

## Demand forecasting

- **Demand history:** there is no real one, so `backend/data/forecasting/central_delhi_history.csv` is
  invented. It covers 24 weeks for the 60 customers of the main scenario, with a weekday pattern, slow
  growth and random variation from a fixed seed. Its scores are not evidence about real demand.
- **Zones and periods:** demand is added up by day in four areas: north-west, north-east, south-west
  and south-east of the depot. A day without orders counts as zero.
- **Methods:** moving averages of the latest days, and of the same weekday in recent weeks. Each
  forecasts one day ahead and is given only the days before it.
- **Testing:** days are never shuffled. The last 28 days are the test, and the 28 before them choose
  the method. Test results do not affect the choice.
- **Scores:** MAE, WAPE and bias. MAPE is not used because it breaks down when demand is near zero.
- **No machine-learning model:** the history is generated from a simple rule, so a complex model
  would mostly show that it can recover that rule.

**Planning with the forecast**

- **Sharing rule:** each area's forecast is rounded to whole units and shared between its orders in
  proportion to their planned demand. Shares are rounded down, and the units left over go to the
  largest remainders. The orders therefore add up exactly to the area's forecast.
- Only the demand changes. Locations, time windows, service times, vehicles and travel costs stay the
  same, and the same planner and checks are used.
- The two plans deliver different amounts, so a change in distance is not called an improvement.
  The app also shows which routes made for the planned orders could not carry the forecast demand.
- Operating cost is shown as distance and route time. No money figure is given, because there are no
  real cost rates behind it.

The [forecast report](../backend/data/forecasting/report.md) has the results. To rebuild the history
and then the report, from `backend`:

```powershell
.venv\Scripts\python -m app.forecasting.demo_history
.venv\Scripts\python -m app.forecasting.report
```

## Solomon benchmark

- Instance files are kept byte for byte, and each result records its file's SHA-256.
- Distances are Euclidean in double precision and never rounded. One unit of distance takes one unit
  of time.
- The depot's time window is every vehicle's shift. All vehicles may be used.
- Files are rejected when a value is missing or not a number, customers are not numbered in order,
  or the depot has demand or service time.
- Methods run one at a time and have no time limit, since each stops by itself. Methods without
  chance run three times, the plans must be identical, and the median time is reported. The adaptive
  search runs once with each of three seeds.
- The [benchmark report](../backend/data/benchmarks/results/report.md) is generated. Before writing
  it, every saved result is rebuilt from its routes and instance file, validated and compared.
- Gaps are measured against [published results](../backend/data/benchmarks/best_known.json) with the
  same goal, rounded to the same two decimals. No gap is given unless every customer is served, and a
  distance gap is given only when the number of vehicles is equal.

## OR-Tools comparison

Google OR-Tools is an outside reference on the Solomon instances. It is not one of RouteWise's
methods and cannot be chosen in the interface. It is installed only with the development tools.

- **Scaling.** OR-Tools needs whole numbers, so values are multiplied by 10,000.
- **Rounding.** Distances go to nearest. Travel, service times, window openings and demands round
  up; window closings and capacities round down. Rounding therefore never allows a late or
  overloaded route, but OR-Tools may miss a route that only just fits.
- **Vehicles first.** With `N` orders, `K` vehicles and longest scaled leg `Cmax`, a plan has at most
  `N + K` legs. Each used vehicle therefore costs `(N + K) * Cmax + 1`, more than any total distance.
  Values that could exceed 64-bit integers are refused.
- **Reported results.** Routes are rebuilt and validated from the original values. A route that
  failed this would stop the run instead of being reported.
- **Search.** Parallel cheapest insertion, then guided local search until the time limit. This
  search has no random seed setting, and results can vary with the speed of the machine.

The [comparison report](../backend/data/benchmarks/results/comparison.md) lists what is and is not
equivalent. A test checks that it matches the saved results.

## Planning runs

- `POST /api/plans` starts a run and returns its ID at once. `GET /api/plans/{id}` returns its
  status, its progress and, once finished, its result. The interface asks at most twice a second.
- One background thread plans one request at a time. Planning is pure Python, so several at once
  would only slow each other down. A single-instance demonstration does not need a job queue service.
- Up to 10 runs may be waiting or running; further requests are refused with an explanation.
- The latest 50 runs are kept in memory and are lost on restart. A database is not justified, because
  the same request gives the same plan again.
- Cancelling takes effect at the next progress report: every round of the adaptive search, and
  between the steps of other methods. Leaving the page's scenario cancels its run too.
- Progress is known only for the main rounds of the adaptive search. Otherwise the bar shows that
  work continues without claiming how much is left.
- Failures return a plain explanation. Details go only to the server log.

`POST /api/plans/compare` compares two finished runs for one scenario. It gives a change in distance
and time only when both serve the same orders with the same demand.

### Downloads

- Both files are made from the stored, validated result; nothing is planned again.
- **JSON** holds the request, the scenario with the demand that was planned, and the full result.
  The plan can be validated again from this file and the road map.
- **CSV** has one row for each departure, stop, return and unserved order. Minutes and loads keep
  full precision; clock times are rounded to the minute.

## Planning workspace

- The setup column holds the scenario and every choice. The results column shows the plan, the map,
  the chosen order, and then the vehicles and routes.
- Unticking a vehicle plans without it. The request lists the vehicles that may be used, so the
  plan, its downloads and its reasons for unserved orders all use the same fleet.
- Choosing a vehicle in the table or on the map fades the others. Choosing a stop also shows the
  order. Everything on the map can be reached from the tables, which work without a map.
- Hiding a route affects only the map. A chosen vehicle is always drawn.
- "Feasible" is explained beside the result, because it does not mean that no better plan exists.
- The plan on screen keeps the demand it was made for when the choices change.
- A plan can be compared with a new baseline run using the same choices, or with any of the last ten
  plans made for the scenario. The service calculates the changes.
- The adaptive search's seed (0 to 999,999) and rounds (100 to 5,000) are under Advanced settings,
  shown only for that method. The service checks the same limits.
- Each unserved order comes with the figures behind its reason, such as the largest vehicle's
  capacity or the earliest possible arrival. They describe an otherwise empty vehicle.
- Benchmark results in the app are the saved ones and are labelled so. They include the instances
  where OR-Tools does better.
- The Run and Compare buttons ignore presses while working instead of being disabled, because a
  disabled button loses the keyboard focus.

## Code structure

- Domain models are standard-library dataclasses. Pydantic validates JSON directly into them, so
  there is no second schema to keep in step.
- `scenario_problems` holds the input rules.
- `validate_plan` recomputes schedules, loads and distances from the stop order and reports any
  value that differs. It shares travel costs with the solvers but no schedule code. That small
  repetition is deliberate: a shared schedule bug would otherwise go unnoticed.
- Solvers share `build_route` and `assemble_plan`. `run_planner` validates every plan before
  returning it. An invalid plan is a defect: it is logged and the API returns an error instead.
- `TravelCosts` is the one source of travel distance and time. It returns nothing when no path
  exists, so a missing road can never become an invented cost.
- Frontend types are generated from the API description, so each payload is defined once, in Python.
- The interface formats values but never calculates plan results.

### Frontend tool versions

TypeScript 5.9 and ESLint 9 are used because the type generator does not support newer TypeScript
and ESLint 10 does not support Node 23. The lockfile was made with npm 11 because npm 10 crashes
while resolving Vitest 4. `npm ci` works with either; to change dependencies on npm 10, use
`npx npm@11 install`.

## Hand-checkable scenario

`backend/data/scenarios/tiny.json` puts the depot and three orders on the corners of a 6 by 8
rectangle. Travel time equals straight-line distance, so every leg is 6, 8 or 10.

Each order has demand 4 and each vehicle capacity 8, so one vehicle cannot serve all three. With
two vehicles, one route has two orders and the other has one:

| Grouping | Distance |
| --- | --- |
| B, C and A | (10 + 6 + 8) + 12 = **36** |
| A, B and C | (6 + 8 + 10) + 16 = 40 |
| A, C and B | (6 + 10 + 8) + 20 = 44 |

The shortest plan is feasible as depot → B → C → depot:

| Stop | Arrival | Service start | Departure | Load |
| --- | --- | --- | --- | --- |
| B | 10 | 10 | 12 | 4 |
| C | 18 | 20 (waits 2) | 22 | 8 |
| Depot | 30 | | | |

The reverse order is infeasible: C cannot start before 20, so B is reached at 28, after its window
closes at 20. The other route, depot → A → depot, returns at 14.

## Installation and Docker

- In Docker, the API also serves the built web interface, so there is one container and one port. It
  is reachable only from the same computer.
- The Docker address is written as `127.0.0.1`, because on Windows some programs try `localhost`
  over IPv6 first and lose about two seconds on every request.
- `backend/constraints.txt` pins the tested version of every Python package, and
  `package-lock.json` does the same for the web interface.
- RouteWise stores nothing between runs, so restarting it is the reset.
