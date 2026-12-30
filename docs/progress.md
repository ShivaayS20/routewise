# Progress log

## Day 1: requirements and foundation

**Done**

- Scenario, vehicle, order, route and plan models.
- Scenario loader that rejects malformed input and lists every problem found.
- Hand-checkable `tiny` scenario, with its best plan worked out in [decisions.md](decisions.md).
- Formatting, linting, strict type checking and tests.

**Evidence:** 25 tests pass on Python 3.13; Ruff and mypy report no issues.

**Authored lines:** backend 219, frontend 0, tests 126.

**Known defects:** none.

**Next (Day 2):** independent plan validator, objective recomputation, and valid and invalid plan
fixtures.

## Day 2: independent plan validator

**Done**

- Plan validator covering assignment, capacity, time windows, service time, shifts, depot return,
  missing paths and misreported values. Each failure has a code and a readable message.
- Objective measurement and ordered comparison for both modes.
- The travel-cost interface and straight-line costs, brought forward from Day 3 because the
  validator needs them.

**Evidence:** 69 tests pass on Python 3.13; Ruff and mypy report no issues. The hand-checked plan is
accepted, and every violation code has a test that triggers it.

**Authored lines:** backend 439, frontend 0, tests 434.

**Known defects:** none.

**Next (Day 3):** nearest-feasible baseline solver and the first API endpoint.

## Day 3: baseline planner and API

**Done**

- Route building and plan assembly shared by all solvers, with a reason for every unserved order.
- Nearest-feasible baseline with repeatable tie-breaking.
- Planner that validates every plan and records algorithm, objective mode, seed and runtime.
- API for health, scenarios and planning, with clear errors for bad requests.

**Evidence:** 101 passed on Python 3.13; Ruff and mypy report no issues. In both objective modes, plans for
100 random scenarios are valid and repeatable. The API was also run and called directly.

**Authored lines:** backend 708, frontend 0, tests 756.

**Known defects:** none.

**Next (Day 4):** React interface that loads a scenario, runs the baseline and shows the result.

## Day 4: first browser interface

**Done**

- React interface that loads a scenario, runs the baseline and shows metrics, routes, stop times,
  loads and unserved orders.
- Loading, empty and error states, with a retry button.
- API types generated from the backend, with a test that fails when they are out of date.

**Evidence:** 102 backend and 15 frontend tests pass; formatting, lint and type checks are clean;
`npm audit` reports no known vulnerabilities. Checked in a browser against the running API,
including with the API stopped and restarted.

**Authored lines:** backend 724, frontend 549, tests 991 (backend 762, frontend 229).

**Known defects:** none. Node 23 prints engine warnings during `npm ci`; Node 22 or 24 does not.

**Next (Day 5):** graph-based shortest paths with caching, and one command to run everything.

## Day 5: road costs and first full run

**Done**

- Directed road graph, Dijkstra's algorithm and a precomputed cost matrix, behind the same cost
  interface as straight-line travel.
- One-way streets, missing paths, shared locations and invalid road data handled explicitly.
- `python start.py` starts the API and interface, and stops both together.

**Evidence:** 143 backend and 15 frontend tests pass; formatting, lint and type checks are clean.
Shortest paths match an independent Floyd–Warshall calculation on 30 random networks. The start
command was tested for a normal stop, a port already in use and a missing installation. The tiny
scenario was run from the browser through validation and back.

**Authored lines:** backend 859 (including `start.py`), frontend 549, tests 1117 (backend 888,
frontend 229).

**Known defects:** none. Road costs are not used by a bundled scenario until the Central Delhi data
is added on Days 11 and 12.

**Next (Day 6):** Clarke–Wright savings and 2-opt.

## Review of Days 1 to 5

**Fixed, each with a test**

- Two scenario files with the same ID: one was silently dropped. Startup now stops with an error.
- Blank IDs were accepted in scenario files.
- Route duration was calculated but missing from the plan summary.
- The opening side of time windows was not tested at its exact limit.

**Evidence:** 149 backend and 16 frontend tests pass; formatting, lint and type checks are clean.
Route building and the plan validator agreed on feasibility for 22,260 generated routes. A clean
copy, without generated files, was installed from the README steps, tested and started.

**Authored lines:** backend 873, frontend 562, tests 1155 (backend 920, frontend 235).

**Still open:** the operational objective can only minimise distance. It should also
offer a choice such as duration.

## Day 6: Clarke–Wright savings and 2-opt

**Done**

- Clarke–Wright savings, including mixed fleets and fleets with too few vehicles.
- 2-opt within routes.
- A choice of goal: distance or total route time. This closes the open item from the review.
- A record of every planning step, each independently validated.
- Method and goal choices in the interface.

**Evidence:** 181 backend and 17 frontend tests pass; formatting, lint and type checks are clean.
Clarke–Wright finds the best tiny plan (36, against 40 for the baseline).

**Informal comparison, not a benchmark:** on 300 small random scenarios with the distance goal,
Clarke–Wright with 2-opt beat the baseline on 222, tied on 39 and did worse on 39. In 9 of those it
served fewer orders. On one 100-order scenario with a long day it used 9 vehicles against 7.

**Authored lines:** backend 1132, frontend 669, tests 1454 (backend 1194, frontend 260).

**Known defects:** none.

**Next (Day 7):** vehicle elimination, relocate and Or-opt.

## Day 7: vehicle elimination, relocate and Or-opt

**Done**

- Vehicle elimination that undoes failed attempts and moves on to the next route.
- Relocate and Or-opt, within and between routes.
- A method that repeats all improvement steps until none helps, available in the interface.
- Surplus Clarke–Wright routes are now eliminated before orders are left unserved.

**Evidence:** 206 backend and 17 frontend tests pass; formatting, lint and type checks are clean.
Relocate and Or-opt results were compared with a search that rebuilds every candidate route.

**Informal comparison, not a benchmark:** three generated 100-order scenarios in Solomon mode.

| Scenario | Vehicles, 2-opt only | Vehicles, full improvement | Time |
| --- | --- | --- | --- |
| Tight windows | 22 | 15 | 0.3 s |
| Wide windows | 14 | 13 | 0.6 s |
| Long day | 9 | 4 | 1.5 s |

Total distance also fell slightly in all three. With the route-time goal, the long-day scenario took
6.4 s.

**Authored lines:** backend 1452, frontend 674, tests 1756 (backend 1496, frontend 260).

**Known defects:** none. On 300 small random scenarios with the distance goal, the full method still
did worse than the baseline on 37, serving fewer orders in 6 of them.

**Next (Day 8):** Solomon benchmark parser and data.

## Day 8: Solomon benchmark

**Done**

- Parser for Solomon's file format that reports the line and reason when a file is malformed.
- Twelve of the 56 public 100-customer instances, two from each group, with their source recorded.
- Benchmark runner that saves every method's result, steps, routes and runtime as JSON.

**Evidence:** 236 backend and 17 frontend tests pass; formatting, lint and type checks are clean. The
parser reads all 56 original instances. A separate script that shares no code with the application
confirmed the routes and distances of all 48 saved results. Two full runs gave identical results
apart from runtimes.

**Totals over the 12 instances**

| Method | Instances fully served | Customers served | Vehicles | Distance | Slowest run |
| --- | --- | --- | --- | --- | --- |
| Baseline | 10 | 1177 of 1200 | 179 | 21480.61 | 0.02 s |
| Savings | 12 | 1200 | 160 | 14753.79 | 0.05 s |
| Savings with 2-opt | 12 | 1200 | 160 | 14618.01 | 0.13 s |
| Savings with full improvement | 12 | 1200 | 102 | 13795.75 | 1.58 s |

The baseline's vehicles and distance are for fewer customers. On C104, C204 and RC208, full
improvement uses fewer vehicles than savings with 2-opt but drives further, as the objective allows.

**Authored lines:** backend 1672, frontend 674, tests 1899 (backend 1639, frontend 260).

**Known defects:** none.

**Next (Day 9):** OR-Tools comparison.

## Day 9: OR-Tools comparison

**Done**

- Adapter that gives OR-Tools the same Solomon problem and goal, scaled to whole numbers.
- A cost per vehicle that is proven to outweigh any total distance, with an integer range check.
- Report generated from the saved results of both solvers, listing what is and is not equivalent.

**Evidence:** 251 backend and 17 frontend tests pass; formatting, lint and type checks are clean. All
24 OR-Tools plans pass the full-precision validator, and a separate script that shares no code with
the application confirmed their routes and distances.

**Result:** on 12 instances, RouteWise's best method beats OR-Tools on 2, matches it on 2 and is
behind on 8, with either 2 or 10 seconds for OR-Tools. RouteWise uses 102 vehicles in total and
OR-Tools 96. See the [comparison](../backend/data/benchmarks/results/comparison.md).

**Authored lines:** backend 2073, frontend 674, tests 2068 (backend 1808, frontend 260).

**Known defects:** none. Tests and type checks were running for part of the OR-Tools run, which may
have slowed some of its searches slightly.

**Next (Day 10):** benchmark reporting.

## Day 10: benchmark report

**Done**

- Report with overall, per-group and per-instance results for every method and OR-Tools.
- Gaps to published best-known results, shown only where the comparison is fair.
- A check that rebuilds every saved result from its routes before the report is written.
- Three timed repeats of each method, which must give identical plans.

**Evidence:** 259 backend and 17 frontend tests pass; formatting, lint and type checks are clean. All
72 saved results pass the check. The best-known values were read from a paper, and for the ten
instances where a second public source gives enough to compare, both agree to within rounding.

**Result:** full improvement serves everyone on all 12 instances with 102 vehicles, 11 above the best
known. OR-Tools uses 96. With the best-known number of vehicles (7 instances), its distance is 13.43%
longer on average. The weakest cases are C104 and C204, at 23% and 38%.

Both benchmarks were rerun with nothing else running, which replaces the Day 9 results. OR-Tools'
distances changed slightly; its vehicle counts and the overall comparison did not.

**Authored lines:** backend 2428, frontend 674, tests 2193 (backend 1933, frontend 260).

**Known defects:** none.

**Next (Day 11):** real roads around Connaught Place from OpenStreetMap.

## Day 11: real roads in central Delhi

**Done**

- Bundled OpenStreetMap road map around Connaught Place, with its area, date, licence and credit.
- Each place is matched to its nearest junction. An order too far from any road is reported.
- Scenarios with real coordinates always use road distances and estimated driving times.
- A small Delhi scenario of made-up orders, where four fail for four different reasons.

**Evidence:** 275 backend and 18 frontend tests pass; formatting, lint and type checks are clean. For
40 random starting junctions, driving times to every junction equal those from NetworkX, a separate
library. The scenario was also run in the browser.

**Result:** the baseline plan drives 10.86 km by road. Straight lines between the same stops add up to
6.85 km. Preparing the nine-order scenario's travel costs takes about 0.1 s.

**Authored lines:** backend 2707, frontend 689, tests 2446 (backend 2165, frontend 281).

**Known defects:** none. Driving speeds are assumptions, and turn restrictions are ignored.

**Next (Day 12):** the main Delhi scenario, with routes drawn on a map that works offline.

## Day 12: routes on an offline map

**Done**

- Main demonstration scenario: 60 made-up orders and eight vans on real Delhi streets.
- The streets each vehicle drives, taken from the planner's own road paths and checked every time.
- A street map with a colour for each vehicle, numbered stops, the depot and unserved orders.
- Narrow screens no longer scroll sideways.

**Evidence:** 286 backend and 20 frontend tests pass; formatting, lint and type checks are clean.
Every piece of every route is checked against the map file, including its one-way direction. In the
browser, the page made no requests to other sites.

**Result:** all methods serve all 60 orders with eight vans. By distance:

| Method | Distance (km) | Planning time (ms) |
|---|---|---|
| Baseline | 108.88 | 3 |
| Savings | 80.48 | 10 |
| Savings with 2-opt | 78.50 | 21 |
| Full improvement | 76.16 | 227 |

**Preparation time:** loading the road map takes about 0.1 s and this scenario's travel costs about
1 s, once at startup. Working out the streets to draw takes about 2 ms for each plan. Times are
medians of three runs and vary with how busy the computer is.

**Authored lines:** backend 2941, frontend 975, tests 2687 (backend 2315, frontend 372).

**Known defects:** none. Where vehicles share a street, the last one drawn covers the others.

**Next (Day 13):** a demand forecast with a simple moving average, tested in date order.

## Day 13: demand forecast

**Done**

- An invented 24-week demand history for the 60 customers of the main scenario, clearly labelled.
- Demand added up by day in four zones around the depot.
- Six moving averages, with the choice made on validation days and scored on later test days.
- A generated report with MAE, WAPE and bias, overall and for each zone.

**Evidence:** 307 backend and 20 frontend tests pass; formatting, lint and type checks are clean.
Changing future days never changes a forecast, and test days do not affect the choice. Three leaks
added on purpose were all caught. The test scores match a separate calculation from the raw file.

**Result:** averaging the same weekday over the last eight weeks was chosen. On the test days its WAPE
is 9.6%, against 21.0% for the best average of the latest days. This says nothing about real demand.

**Authored lines:** backend 3341, frontend 975, tests 2890 (backend 2518, frontend 372).

**Known defects:** none. The forecast does not affect planning yet.

**Next (Day 14):** plan with the forecast demand and compare it with the planned orders.

## Day 14: planning with the forecast

**Done**

- Each area's forecast is shared between its orders, and the same planner then uses those amounts.
- A choice in the app between planned orders and forecast demand.
- Both plans side by side: orders, demand, vehicles, space used, distance and route time.
- A warning that names the routes that could not carry the forecast demand.

**Evidence:** 335 backend and 22 frontend tests pass; formatting, lint and type checks are clean.
Order amounts add up to every area's forecast, and nothing but demand changes. The feature was also
used in the browser. A map test that sometimes checked too early now waits for the map.

**Result:** the forecast is 603 units against 577 planned. If it were right, two of the eight routes
that full improvement makes for the planned orders would be too full. Planning for the forecast
serves everyone, over 82.50 km instead of 76.16 km. The baseline leaves one order unserved.

**Authored lines:** backend 3573, frontend 1156, tests 3097 (backend 2662, frontend 435).

**Known defects:** none. The demand history is invented, so none of this is evidence about real demand.

**Next (Day 15):** an adaptive large neighbourhood search to shorten routes further.

## Day 15: adaptive search

**Done**

- Adaptive large neighbourhood search with three ways to remove orders and two to put them back.
- A seed and a fixed number of rounds, so every result can be repeated exactly.
- Benchmark runs with three seeds, and OR-Tools rerun with limits of 2, 10 and 30 seconds.
- The method can be chosen in the app.

**Evidence:** 351 backend and 22 frontend tests pass; formatting, lint and type checks are clean. All
120 saved results pass the report's check. A separate script confirmed the 36 adaptive search runs,
and two of them were rerun and gave identical routes.

**Result on the 12 Solomon instances**

| Method | Vehicles | Distance | Average time |
|---|---|---|---|
| Full improvement | 102 | 13795.75 | 0.97 s |
| Adaptive search, seed 1 | 95 | 12816.86 | 16.04 s |
| OR-Tools, 30 s | 96 | 12879.33 | 30.02 s |
| Best known | 91 | 12678.75 | |

Against OR-Tools with 30 s, the adaptive search is better on 7, equal on 2 and worse on 3. It uses
four vehicles more than the best known. Its weakest distance is on C204, 13.64% above the best known.

**Result in Delhi:** 75.36 km against 76.16 km for the shortest distance, and 13 h 5 min against
16 h 3 min for the shortest route time. Planning takes about 3 seconds.

**Authored lines:** backend 4142, frontend 1164, tests 3267 (backend 2831, frontend 436).

**Known defects:** none. The page waits while the search runs and cannot show its progress yet.

**Next (Day 16):** handling of longer runs, and CSV and JSON exports.

## Day 16: planning runs and downloads

**Done**

- Planning runs in the background with a status, a progress bar and a Cancel button.
- CSV and JSON downloads of the validated plan.
- API endpoints to compare two plans and to list the benchmark results.
- Forecast planning uses the same runs, which replaces its separate endpoint.

**Evidence:** 376 backend and 25 frontend tests pass; formatting, lint and type checks are clean.
Tests download every method's Delhi plan for planned and forecast demand, compare both files with the
stored plan, and validate the plan again from the JSON file. In the browser, all five methods ran,
both files listed the same stops as the page, and cancelling stopped the run on the server.

**Authored lines:** backend 4596, frontend 1270, tests 3676 (backend 3160, frontend 516).

**Known defects:** none. Plans are lost when the service restarts, and their download links then
fail. The benchmark list is not shown in the app yet.

**Next (Day 17):** the full planning workspace, including choosing vehicles.

## Day 17: planning workspace

**Done**

- Two-column workspace with the plan summary, map, order details and vehicle table together.
- Planning with only the chosen vehicles, and a Reset button for every choice.
- Vehicles and stops can be selected from the tables or the map; routes can be hidden or fitted.
- Order details before planning, when delivered and when unserved.
- Route time, waiting and load for each vehicle, calculated by the planner.
- Clear screens before planning, while it runs, when it fails and when nothing can be planned.

**Evidence:** 380 backend and 28 frontend tests pass; formatting, lint and type checks are clean. All
three scenarios were tried in the browser at laptop size, and the page does not scroll sideways on a
phone.

**Result:** without two of its eight vans, full improvement serves 50 of the 60 Delhi orders and
lists the other ten.

**Authored lines:** backend 4641, frontend 1816, tests 3832 (backend 3206, frontend 626).

**Known defects:** none. On a phone the plan appears below the choices, so it needs scrolling.

**Next (Day 18):** comparing methods, advanced settings, and an offline check.

## Day 18: comparison, explanations and polish

**Done**

- Side-by-side comparison with the baseline or an earlier plan, using real runs.
- The figures behind each unserved order's reason.
- What each step of a method changed.
- Advanced settings for the adaptive search.
- Benchmark results in the app, for every method and instance.

**Evidence:** 388 backend and 33 frontend tests pass; formatting, lint and type checks are clean.

- **Offline:** with every outside connection refused, the service planned all three scenarios with all
  five methods and exported each plan. In the browser, the page requested nothing from another site.
- **Accessibility:** all 467 visible texts checked meet a contrast of 4.5 to 1, every control has a
  name, and planning can be run from the keyboard.
- **Phone:** the page does not scroll sideways, and it moves to the plan once planning starts.

**Defects found and fixed:** on a phone the page ended up below the new plan, and pressing Run
planning lost the keyboard focus.

**Result:** for the Delhi orders, the adaptive search drives 75.4 km against the baseline's 108.9 km,
30.8% less, with the same orders and vehicles.

**Authored lines:** backend 4769, frontend 2290, tests 4068 (backend 3266, frontend 802).

**Known defects:** none. The offline check did not switch the computer's network off.

**Next (Day 19):** end-to-end hardening, Docker and a clean install.

## Day 19: end-to-end hardening

**Done**

- Docker Compose setup, `.env.example`, and reset and shutdown steps in the README.
- Pinned versions of all Python packages.
- The API can serve the built web interface, so everything can run on one port.

**Evidence:** 389 backend and 33 frontend tests pass; formatting, lint and type checks are clean.

- **Clean install:** a fresh copy of the staged files, in an empty folder on the same Windows computer,
  was installed with the README commands. It got exactly the pinned versions and passed every check.
- **Demo:** in that copy, a script ran all five methods, the comparison, both exports, the forecast and
  the failure scenario, with `start.py` and again on one port.
- **Docker:** the image (221 MB) builds and starts, and passes the same demo. With the container's
  network off, it still planned the Delhi orders. Stopping and changing the port work as documented.
- **Benchmarks:** repeating the 60 saved seed-1 runs gave exactly the same routes.
- **Speed:** on the Delhi orders, the simpler methods take up to about 0.2 s and the adaptive search
  about 3 s. The API loads in about 2 s and peaks at 59 MB before any planning.
- **Dependencies:** npm reports no known vulnerabilities; the Python packages were not scanned. All
  declared licences are open source, and no secrets were found.

**Authored lines:** backend 4781, frontend 2290, tests 4076 (backend 3274, frontend 802).

**Known gaps:** the project has no licence of its own yet, and none was found for the Solomon files.

**Next (Day 20):** recruiter demo and release.
