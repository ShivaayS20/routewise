# RouteWise

A constraint-aware delivery planning and route optimisation platform that combines demand
planning, real road-network travel costs and benchmarked optimisation algorithms.

**Status:** in development. See the [progress log](docs/progress.md).

- Five planning methods, from a simple baseline to an adaptive search.
- Real roads in central Delhi, drawn on a street map that works without internet.
- Planning for the orders as they are or for a simple demand forecast.
- Side-by-side comparison of plans, reasons for every unserved order, and CSV and JSON downloads.
- Results on 12 public Solomon benchmark instances, next to OR-Tools.

## Quick start with Docker

With [Docker](https://docs.docker.com/get-started/get-docker/) running, from the repository root:

```powershell
docker compose up --build
```

Open <http://127.0.0.1:8080>, and press **Run planning**. The first start downloads what it needs;
after that no internet is required. To use another port, copy `.env.example` to `.env` and change it.

Press Ctrl+C to stop. To remove everything Docker made for RouteWise:

```powershell
docker compose down --rmi local
```

## Development

Requires Python 3.13 or later, and Node 20.19 or later (22 or 24 recommended). Commands are for
PowerShell, starting from the repository root.

Install once:

```powershell
cd backend
python -m venv .venv
.venv\Scripts\python -m pip install -c constraints.txt -e ".[dev]"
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

RouteWise saves nothing between runs. The latest 50 plans are kept until the service restarts, so
**restarting it resets everything**. If you have replaced the saved benchmark results, get the
original files back with `git restore backend/data`.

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
