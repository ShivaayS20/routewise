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
- **More routes than vehicles:** routes with the most orders get vehicles first, each taking the
  smallest that fits. Orders left over are inserted where they add least, hardest to place first.
  Any that still do not fit are reported as unserved. Route elimination will run before this step.
  *(planned)*

This is a heuristic. On some small mixed-fleet scenarios it does worse than the baseline.

## 2-opt

Each route repeatedly takes the feasible segment reversal that lowers its cost most, until none
helps. Stops stay on their vehicle, so 2-opt cannot change the vehicle count or orders served.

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

The road graph is tested but no bundled scenario uses it yet. The Central Delhi scenario will.

## Input errors and unserved orders

Malformed input, such as duplicate IDs, negative demand or a window that closes before it opens,
is rejected with every problem listed. A well-formed order that no vehicle can serve is accepted
and reported as unserved, because that is a planning result.

An unserved order's reason comes from trying it alone on each vehicle. If some vehicle could serve
it alone, the reason is `no_feasible_insertion`: the finished routes had no room for it. Otherwise
the reason names the limit: `capacity`, `time_window`, `shift` or `unreachable`. If vehicles fail
for different reasons, a time or path limit is reported ahead of capacity.

## OR-Tools comparison *(planned)*

Travel times are rounded up so that rounding cannot hide a late arrival.
Distance costs are rounded to nearest. OR-Tools may therefore miss a route that only just fits,
which the benchmark report must state.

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
