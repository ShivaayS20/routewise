# RouteWise and OR-Tools on Solomon instances

Generated from `solomon.json` and `or_tools.json` by `app.benchmarks.comparison`.

Each cell shows vehicles, then distance. RouteWise is the full improvement method.

| Instance | RouteWise | Time | OR-Tools, 2 s | OR-Tools, 10 s |
| --- | --- | --- | --- | --- |
| C101 | 10 / 828.94 | 0.27 s | 10 / 828.94 | 10 / 828.94 |
| C104 | 10 / 1014.58 | 0.55 s | 10 / 966.24 | 10 / 881.21 |
| C201 | 3 / 591.56 | 0.28 s | 3 / 591.56 | 3 / 591.56 |
| C204 | 3 / 813.17 | 0.79 s | 3 / 629.27 | 3 / 616.35 |
| R101 | 21 / 1793.50 | 0.41 s | 19 / 1682.26 | 19 / 1680.67 |
| R112 | 11 / 1003.28 | 0.92 s | 10 / 1043.87 | 10 / 1006.89 |
| R201 | 4 / 1396.97 | 0.88 s | 4 / 1341.60 | 4 / 1254.57 |
| R211 | 3 / 838.25 | 1.66 s | 3 / 885.02 | 3 / 860.21 |
| RC101 | 18 / 1769.34 | 0.50 s | 16 / 1740.02 | 16 / 1682.13 |
| RC108 | 12 / 1249.24 | 0.34 s | 11 / 1262.52 | 11 / 1219.06 |
| RC201 | 4 / 1605.72 | 2.39 s | 4 / 1515.21 | 4 / 1486.75 |
| RC208 | 3 / 891.21 | 1.37 s | 3 / 1043.29 | 3 / 960.27 |

## Summary

- Against OR-Tools with 2 s, RouteWise is better on 2, equal on 2 and worse on 8 of 12. Vehicles in total: 102 against 96.
- Against OR-Tools with 10 s, RouteWise is better on 2, equal on 2 and worse on 8 of 12. Vehicles in total: 102 against 96.

Results are compared by customers served, then vehicles, then distance to two decimals.

## What is the same

- Instance files, checked by SHA-256.
- Capacity, time windows, service times, depot hours and number of vehicles.
- Goal: serve everyone, then use the fewest vehicles, then drive the shortest distance.
- Every plan is rebuilt and validated from the original, unrounded values.

## What is different

- **Whole numbers.** OR-Tools only accepts integers, so values are multiplied by 10,000. Distances to nearest. Travel, service times, window openings and demands up; window closings and capacities down, so that rounding never allows a late or overloaded route. It may therefore miss a route that only just fits.
- **Vehicles first.** OR-Tools minimises one number, so each used vehicle costs more than any possible total distance. That cost is only used inside its search.
- **Stopping.** RouteWise stops when no move helps. OR-Tools always searches until its time limit, so its results can vary between runs and machines.
- **Language.** RouteWise is written in Python and OR-Tools' search in C++, so the times compare the programs, not the algorithms.

Neither solver proves that its plans are the best possible. These instances are a subset, so the results do not describe the whole benchmark.

## Configuration

- OR-Tools 9.15.6755, first solution `PARALLEL_CHEAPEST_INSERTION`, search `GUIDED_LOCAL_SEARCH`. This search has no random seed setting.
- OR-Tools runs: Python 3.13.5, Windows AMD64, AMD64 Family 25 Model 68 Stepping 1, AuthenticAMD.
- RouteWise runs: Python 3.13.5, Windows AMD64, AMD64 Family 25 Model 68 Stepping 1, AuthenticAMD.
