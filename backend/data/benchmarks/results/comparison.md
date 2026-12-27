# RouteWise and OR-Tools on Solomon instances

Generated from `solomon.json` and `or_tools.json` by `app.benchmarks.comparison`.

Each cell shows vehicles, then distance. RouteWise is the adaptive search with seed 1.

| Instance | RouteWise | Time | OR-Tools, 2 s | OR-Tools, 10 s | OR-Tools, 30 s |
| --- | --- | --- | --- | --- | --- |
| C101 | 10 / 828.94 | 9.49 s | 10 / 828.94 | 10 / 828.94 | 10 / 828.94 |
| C104 | 10 / 824.78 | 11.80 s | 10 / 966.24 | 10 / 881.21 | 10 / 881.21 |
| C201 | 3 / 591.56 | 19.56 s | 3 / 591.56 | 3 / 591.56 | 3 / 591.56 |
| C204 | 3 / 671.14 | 29.97 s | 3 / 629.27 | 3 / 616.35 | 3 / 608.65 |
| R101 | 19 / 1669.48 | 10.21 s | 19 / 1682.26 | 19 / 1671.87 | 19 / 1653.53 |
| R112 | 10 / 999.57 | 12.91 s | 10 / 1043.87 | 10 / 1006.89 | 10 / 1003.34 |
| R201 | 4 / 1287.29 | 14.83 s | 4 / 1341.60 | 4 / 1254.57 | 4 / 1254.57 |
| R211 | 3 / 816.51 | 21.93 s | 3 / 885.02 | 3 / 860.21 | 3 / 838.74 |
| RC101 | 15 / 1665.74 | 12.67 s | 16 / 1740.02 | 16 / 1682.13 | 16 / 1669.37 |
| RC108 | 11 / 1147.49 | 10.72 s | 11 / 1262.52 | 11 / 1249.40 | 11 / 1177.72 |
| RC201 | 4 / 1443.85 | 15.79 s | 4 / 1515.21 | 4 / 1486.75 | 4 / 1472.20 |
| RC208 | 3 / 870.53 | 22.56 s | 3 / 1043.29 | 3 / 960.27 | 3 / 899.50 |

## Summary

- Against OR-Tools with 2 s, RouteWise is better on 9, equal on 2 and worse on 1 of 12. Vehicles in total: 95 against 96.
- Against OR-Tools with 10 s, RouteWise is better on 8, equal on 2 and worse on 2 of 12. Vehicles in total: 95 against 96.
- Against OR-Tools with 30 s, RouteWise is better on 7, equal on 2 and worse on 3 of 12. Vehicles in total: 95 against 96.

Results are compared by customers served, then vehicles, then distance to two decimals.

## What is the same

- Instance files, checked by SHA-256.
- Capacity, time windows, service times, depot hours and number of vehicles.
- Goal: serve everyone, then use the fewest vehicles, then drive the shortest distance.
- Every plan is rebuilt and validated from the original, unrounded values.

## What is different

- **Whole numbers.** OR-Tools only accepts integers, so values are multiplied by 10,000. Distances to nearest. Travel, service times, window openings and demands up; window closings and capacities down, so that rounding never allows a late or overloaded route. It may therefore miss a route that only just fits.
- **Vehicles first.** OR-Tools minimises one number, so each used vehicle costs more than any possible total distance. That cost is only used inside its search.
- **Stopping.** RouteWise stops after a fixed number of rounds, so its results repeat exactly. OR-Tools always searches until its time limit, so its results can vary between runs and machines.
- **Time.** The two were not given equal time. RouteWise's own time is in the table.
- **Language.** RouteWise is written in Python and OR-Tools' search in C++, so the times compare the programs, not the algorithms.

Neither solver proves that its plans are the best possible. These instances are a subset, so the results do not describe the whole benchmark.

## Configuration

- OR-Tools 9.15.6755, first solution `PARALLEL_CHEAPEST_INSERTION`, search `GUIDED_LOCAL_SEARCH`. This search has no random seed setting.
- OR-Tools runs: Python 3.13.5, Windows AMD64, AMD64 Family 25 Model 68 Stepping 1, AuthenticAMD.
- RouteWise runs: Python 3.13.5, Windows AMD64, AMD64 Family 25 Model 68 Stepping 1, AuthenticAMD.
