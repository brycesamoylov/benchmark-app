# Local setup with fictional data

For guided folder restoration, open **Setup & Import** (`/setup/`). Staff can upload the
Google Drive ZIP directly; see [Setup wizard](SETUP_WIZARD.md) for the exact expected filenames,
fictional example and private-host settings. The default development instance rejects real data.

Use Python 3.13, Node 24 and pnpm 11. Install the checked-in lockfiles in a new development
environment (`uv sync --frozen`, then `pnpm install --frozen-lockfile` in apps/dashboard).
Build the dashboard with `pnpm run build` in apps/dashboard. Telemetry should be disabled using
`NEXT_TELEMETRY_DISABLED=1 DO_NOT_TRACK=1`.

From the source directory, using the selected Linux Python environment:

```bash
python -m packages.development.synthetic --workspace /absolute/new/synthetic-workspace
set -a
source /absolute/new/synthetic-workspace/runtime.env
set +a
python -m uvicorn apps.api.main:app --host 127.0.0.1 --port 8001 --no-access-log
```

Open http://127.0.0.1:8001/ . Ctrl+C stops the server. Port 8001 lets an unchanged operational
installation continue on port 8000. The dashboard is a static export served by FastAPI on one
origin, so a separate Next development server is unnecessary for this launch.

All generated CSV, XLSX, JSON and databases live in the chosen fictional workspace. Its
runtime.env explicitly selects fictional configuration and all paths. Do not reuse this
runtime.env for operational use. Do not point tests at an operational database.

For first-run use, configure external files and run `python -m packages.configuration init`.
An explicit `--database`, `--portfolio`, `--goals`, or `--goal-rules` takes precedence. Initialization
refuses existing paths; it never rebuilds or migrates them. Initializing without portfolio or
catalog creates an empty import-ready database. Goal features honestly remain unavailable until
configuration is supplied. To attach a portfolio/catalog at initialization, select those external
files before initialization. Subsequent goal edits use the existing draft/publish/rollback system.

Existing installations can retain an absolute DASHBOARD_DATABASE_PATH and DASHBOARD_STATIC_PATH.
Do not change a working launch script just to use these source changes. Adopt the new application
only after testing a disposable copy and approving any operational configuration installation.
