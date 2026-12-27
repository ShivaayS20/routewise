# RouteWise

A constraint-aware delivery planning and route optimisation platform that combines demand
planning, real road-network travel costs and benchmarked optimisation algorithms.

**Status:** in development. Four planning methods run from the browser on a tiny test scenario:
a baseline, Clarke–Wright savings, savings with 2-opt, and savings with vehicle elimination and full
local search. Real roads, benchmarks and the map are still to come. See the [progress log](docs/progress.md).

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

## Documentation

- [Design decisions](docs/decisions.md)
- [Progress log](docs/progress.md)
