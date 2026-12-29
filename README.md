# RouteWise

A constraint-aware delivery planning and route optimisation platform that combines demand
planning, real road-network travel costs and benchmarked optimisation algorithms.

**Status:** in development. Five planning methods run from the browser, and routes are drawn
on a street map of central Delhi that works offline. The methods also run on 12 public Solomon
benchmark instances. Plans can use the planned orders or a
simple demand forecast.
See the [progress log](docs/progress.md).

## Development

Requires Python 3.13 or later, and Node 20.19 or later (22 or 24 recommended). Commands are for
PowerShell, starting from the repository root.

Install once:

```powershell
cd backend
python -m venv .venv
.venv\Scripts\python -m pip install -e ".[dev]"
cd ..\frontend
npm ci
```

Start everything from the repository root, then open <http://localhost:5173>:

```powershell
python start.py
```

Press Ctrl+C to stop. To restart the API automatically while editing it, run the two parts in
separate terminals instead: `.venv\Scripts\python -m uvicorn app.main:app --reload` in `backend`
and `npm run dev` in `frontend`.

A finished plan can be downloaded as CSV or JSON. The latest 50 plans are kept until the service
restarts.

Interactive API documentation is at <http://127.0.0.1:8000/docs>.

### Checks

| From `backend` | From `frontend` |
| --- | --- |
| `.venv\Scripts\ruff format --check . ../start.py` | `npm run format:check` |
| `.venv\Scripts\ruff check . ../start.py` | `npm run lint` |
| `.venv\Scripts\mypy` | `npm run typecheck` |
| `.venv\Scripts\pytest` | `npm test` |

After changing an API model, run `.venv\Scripts\python -m app.export_openapi` in `backend` and
`npm run types` in `frontend`. A backend test fails if this is forgotten.

### Benchmarks

The [benchmark report](backend/data/benchmarks/results/report.md) compares every method with OR-Tools
and the best published results. To reproduce it, run every method on the bundled Solomon instances
from `backend`:

```powershell
.venv\Scripts\python -m app.benchmarks.runner
```

This replaces `data/benchmarks/results/solomon.json`. Add instance names, such as `C101 R112`, to run
only those without saving. To run OR-Tools on the same instances as a reference, which takes about
9 minutes, and update the [comparison](backend/data/benchmarks/results/comparison.md):

```powershell
.venv\Scripts\python -m app.benchmarks.comparison
```

Then check every saved result and rewrite the report:

```powershell
.venv\Scripts\python -m app.benchmarks.report
```

See the [data source](backend/data/benchmarks/solomon/SOURCE.md).

## Documentation

- [Benchmark report](backend/data/benchmarks/results/report.md)
- [Demand forecast report](backend/data/forecasting/report.md) (invented data)
- [Design decisions](docs/decisions.md)
- [Progress log](docs/progress.md)

## Map data

Road data © [OpenStreetMap contributors](https://www.openstreetmap.org/copyright), available under the
Open Database License. Delivery orders are made-up demonstration data.
