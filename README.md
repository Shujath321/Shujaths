# DUET Electrical Network GIS

A web application for viewing and analysing an electrical distribution network stored in **PostgreSQL/PostGIS**.

- **Backend** (`backend/`): FastAPI REST API (Python) that reads the network from PostGIS.
- **Frontend** (`frontend/`): Angular 17 single-page app with an OpenLayers map.
- **Data**: `SS1_final.gpkg`, a GeoPackage of the SS1 substation network (11 layers), loaded into the PostGIS schema `electrical_final`.

---

## 1. What it does

| Feature | Endpoint(s) |
|---|---|
| List all devices (transformers, breakers, switches, fuses) with coordinates | `GET /api/v1/devices`, `GET /api/v1/devices/{device_id}` |
| List junctions and distribution lines | `GET /api/v1/junctions`, `GET /api/v1/lines` |
| List substations and their assets, filterable by asset class | `GET /api/v1/substations`, `/substations/{id}`, `/substations/{id}/components`, `/substations/{id}/components/{component_type}` |
| Trace the network upstream/downstream from any asset, stopping at open switches | `POST /api/v1/network/trace` |
| Open/close a switch (saved to the database) | `PATCH /api/v1/switches/{switch_id}/toggle` |
| Health check (database and GeoServer status) | `GET /health` |
| GeoServer helper endpoints (optional) | `GET /api/v1/gis/config`, `/gis/geoserver/status`, `/gis/layers` |

Interactive API docs are served by the backend at `/docs` (Swagger UI).

---

## 2. Project flow

```mermaid
flowchart LR
    GPKG["SS1_final.gpkg"] -->|"scripts/load_gpkg.py"| PG[("PostgreSQL + PostGIS<br/>schema: electrical_final")]
    PG --> API["FastAPI backend<br/>routes, controllers, SQL"]
    API -->|"JSON / GeoJSON"| UI["Angular frontend<br/>OpenLayers map"]
    UI -->|"REST /api/v1"| API
    API -. "optional: cache invalidation" .-> GS["GeoServer"]
```

1. **Data load:** `backend/scripts/load_gpkg.py` stages and validates each substation GeoPackage, then initializes or appends to `electrical_final`. Each layer becomes one table with a `geom` column (EPSG:4326), an `id` key and a GiST spatial index.
2. **Backend request path:** `routes/` (URL definitions) -> `controllers/network_controller.py` (SQL and business logic) -> PostGIS. Responses are validated by the Pydantic models in `schemas/`.
3. **Frontend:** `frontend/src/app/services/network.service.ts` calls the API. The map and sidebar components render the devices, lines and substation assets.

### Network trace (how it works)
`POST /api/v1/network/trace` builds a graph from the `distribution line` table (`from_asset` -> `to_asset`) and runs a breadth-first search from `start_asset_id`.

- `direction` is `downstream` (default), `upstream` or `both`.
- Assets in `air cb`, `Switch` and `load breaker Switch` whose status is `OPEN`, `TRIPPED` or `OFF` are treated as open switches. The search stops there and lists them in `stopped_at_open_switches`. The start asset itself is never treated as a stop.

### Multi-circuit visualization (how it works)
The **Multi-Circuit View** tab shows every circuit on poles, towers and underground routes (spec section 3.12). A **circuit is a complete path that carries power from one endpoint to another**. There is no circuit or jumper table, so circuits and jumpers are derived by walking the `distribution line` and `pole` layers:

- **Endpoints:** a circuit starts at a *source* (a node nothing feeds, `SS01-OHL` in SS1) and ends at an *outgoing group* (a busbar or board that feeds two or more terminating outgoing feeders, such as `SS01-LV01A`) or at a single dead-end node (such as the last pole of a pole line). The group's outgoing feeders are listed on the circuit as its members. A group that also feeds a pole line ends one circuit, and the run continues as further circuits.
- **Shared infrastructure:** circuits that pass through the same section or pole share it. A section lists every circuit through it, and the map draws only the real line geometry, once per section, with interleaved colour stripes (one per circuit) where circuits share it. Clicking a shared section lets you pick which circuit to inspect.
- **Parallel cables:** `no_of_circuits` on a section is the number of parallel cables. Every path through one becomes that many circuits (`run 1`, `run 2`, ...).
- **Names:** a circuit is `<source> → <end>`, with `via <node>` when two routes share the same endpoints, and `(run n)` for parallel runs. The id is `<source>><end>` with an optional `|p<n>` (route) and `|r<n>` (run), for example `SS01-OHL>SS01-DB09|p2|r1`. Ids are URL-encoded in requests.
- **Connectivity:** traced from the source node over `from_asset` -> `to_asset`, using the same open-switch rule as the network trace. Each section is `ENERGIZED`, `DE-ENERGIZED`, `OUT OF SERVICE` or `UNVERIFIED`. A circuit is `ENERGIZED` only if all its sections are, otherwise `PARTIALLY ENERGIZED` or the worst state.
- **Jumpers** at a pole come from each circuit passing through it: a circuit that continues through the pole has a `THROUGH` jumper, one that starts or ends there has a `TERMINATION` (side `INCOMING` or `OUTGOING`).
- **Asset ids:** ids are normalised when joining, so data typos such as `SSO1-PO7` or `SS01-PO5` still connect to `SS01-P07` / `SS01-P05`. Sections that end up on no source-to-end path are listed under a circuit named `UNASSIGNED`, with a data note.
- **Pole Elevation View:** the pole panel has an **Open Pole Elevation View** button. The view itself is still a placeholder; the button passes it the pole id and its circuit ids.

For SS1 this gives 7 source-to-end paths, which are 11 circuits once parallel cables are counted, over the 58 line sections (each counted once).

| Endpoint | Returns |
|---|---|
| `GET /api/v1/circuits?substation_id=all&infrastructure=all` | all circuits with geometry, specs, status and connectivity, plus the structures. `infrastructure` is `all`, `overhead`, `underground` or `unspecified` |
| `GET /api/v1/circuits/{circuit_id}` | one circuit with an aggregated `specifications` block (source, end, route, outgoing feeders, voltage levels, conductors and so on) |
| `GET /api/v1/structures/{structure_id}/circuits` | the circuits and jumpers at one pole or tower |

This needs `DB_SCHEMA=electrical_final`. Map styling: colour = circuit, solid line = overhead, dashed = underground, dotted = unspecified, red dashed = out of service, faded = de-energized. Role-based permissions are not implemented because the backend has no authentication.

### Switch toggle
`PATCH /api/v1/switches/{switch_id}/toggle` looks up the asset by `asset_id` in `air cb`, `breaker`, `Switch`, `load breaker Switch` and `fuse`, flips its status between `CLOSED` and `OPEN`, and saves it with an `UPDATE`. It then tries to invalidate the GeoServer tile cache for that layer. If GeoServer is not running, this is skipped and the toggle still succeeds. **Toggling changes the database**, so toggle again to restore the original state.

---

## 3. Repository layout

```
.
├── backend/
│   ├── app/
│   │   ├── main.py               # FastAPI app, CORS, router registration
│   │   ├── config/               # settings.py (env vars), database.py (engine/session)
│   │   ├── routes/               # health.py, network.py, gis.py
│   │   ├── controllers/          # health_controller.py, network_controller.py
│   │   ├── schemas/              # Pydantic request/response models
│   │   ├── models/               # SQLAlchemy models (legacy "electrical" schema)
│   │   └── services/             # geoserver_service.py (optional GeoServer integration)
│   ├── scripts/
│   │   ├── load_gpkg.py          # GeoPackage importer (needs ogr2ogr + psql on PATH)
│   │   ├── Dockerfile.import     # container definition for the importer
│   │   └── smoke_test.py         # end-to-end API check (see section 6)
│   ├── requirements.txt
│   ├── run.py                    # alternative launcher (uses HOST/PORT/DEBUG from .env)
│   └── .env.example
└── frontend/
    ├── src/app/                  # components, services, models, utils (config.ts, map.utils.ts)
    └── package.json
```

---

## 4. Prerequisites

| Tool | Notes |
|---|---|
| PostgreSQL + **PostGIS** | Developed and tested with PostgreSQL 16 + PostGIS 3.4. Newer versions should work. |
| Python 3.11+ | Needed for a native import (section 5.4); tested with 3.13. |
| Node.js 18.13+ (LTS) and npm | Needed by Angular 17. |
| Git | |
| GDAL (`ogr2ogr`) and the PostgreSQL command-line client (`psql`) | Both must be on `PATH` for `scripts/load_gpkg.py`. QGIS/OSGeo4W includes `ogr2ogr`. |

The importer container (section 5.4) already includes GDAL, `psql` and Python, so you can use it instead of installing them. QGIS and pgAdmin are optional.

---

## 5. Setup

Commands below are for Windows PowerShell. On macOS/Linux, replace `venv\Scripts\Activate.ps1` with `source venv/bin/activate`.

### 5.1 Get the code
```powershell
git clone https://github.com/AmanInovaantage/hitachi_backend.git
cd hitachi_backend
```

### 5.2 Create the database and enable PostGIS
Either use pgAdmin (create database `electrical_final`, then in its Query Tool run the `CREATE EXTENSION` line), or `psql`:

```powershell
# Windows: psql is not on PATH by default. Add it for this window (adjust the version folder if needed):
$env:Path += ";C:\Program Files\PostgreSQL\18\bin"
# Configure PostgreSQL client authentication before running psql. On a local dev machine you can set
# $env:PGPASSWORD = "..." for this window only; never commit passwords.

psql -U postgres -c "CREATE DATABASE electrical_final;"
psql -U postgres -d electrical_final -c "CREATE EXTENSION IF NOT EXISTS postgis;"
psql -U postgres -d electrical_final -c "SELECT PostGIS_Full_Version();"
```
The last command should print a PostGIS version. The database name is up to you, but the **schema** must be `electrical_final` (it is hardcoded in the backend SQL). The loader creates the schema for you.

### 5.3 Install backend dependencies
```powershell
cd backend
python -m venv venv
venv\Scripts\Activate.ps1
pip install -r requirements.txt
```
If PowerShell blocks activation, run `Set-ExecutionPolicy -Scope CurrentUser RemoteSigned` once.

### 5.4 Load the data
`scripts/load_gpkg.py` takes no database arguments. It connects through the standard PostgreSQL environment variables (`PGHOST`, `PGPORT`, `PGDATABASE`, `PGUSER`, `PGPASSWORD`, or a configured PostgreSQL service or password file), uses `ogr2ogr` and `psql` from `PATH`, and never prompts for a password. Use a password file or your deployment's secret store for shared environments.

**Native import, Windows PowerShell.** Run from the repository root, in **the same terminal window** that sets the variables:

```powershell
$env:PGHOST = "localhost"
$env:PGPORT = "5432"
$env:PGUSER = "postgres"
$env:PGPASSWORD = "YOUR_POSTGRES_PASSWORD"   # local dev only
$env:PGDATABASE = "electrical_final"         # the database from step 5.2

# First import into an empty PostGIS database
python backend\scripts\load_gpkg.py C:\path\to\SS1_final.gpkg --substation SS01 --initialize
```
`ogr2ogr` and `psql` must both be on `PATH` (check with `ogr2ogr --version` and `psql --version`). On Windows with QGIS installed, run the commands from the **OSGeo4W Shell**, after adding PostgreSQL's `bin` folder with `set PATH=%PATH%;C:\Program Files\PostgreSQL\18\bin` (and `set PGHOST=...` and so on instead of `$env:`).

**Native import, macOS/Linux:**
```sh
# First import into an empty PostGIS database
python3 backend/scripts/load_gpkg.py /path/to/SS1.gpkg --substation SS01 --initialize

# Validate and then add a later substation
python3 backend/scripts/load_gpkg.py /path/to/SS02.gpkg --substation SS02 --dry-run
python3 backend/scripts/load_gpkg.py /path/to/SS02.gpkg --substation SS02
```
Run `python backend\scripts\load_gpkg.py --help` to see all options.

**Docker.** Build with `docker build -f backend/scripts/Dockerfile.import -t duet-importer backend/scripts`. Pass the PostgreSQL connection settings with `--env-file`, bind-mount the directory containing the GeoPackage read-only at `/data`, and pass the file path inside the container:

```sh
docker run --rm --env-file pg-client.env --mount "type=bind,source=/absolute/path/to/datasets,target=/data,readonly" duet-importer /data/SS02.gpkg --substation SS02
```
Use a database hostname reachable from the container. On Docker Desktop, use `host.docker.internal` for a database on your host. The import role needs permission to create staging schemas, insert into the destination, and create its per-table uniqueness indexes on first use.

**How the import behaves:**
1. Checks that the GeoPackage has exactly one layer for each of the 11 expected names.
2. Imports each layer into a staging schema named `electrical_stage_<timestamp>_<id>`.
3. Validates row counts, geometry validity, SRID 4326 and the `id`, `asset_id` and `substation` columns the API needs.
4. With `--initialize`, creates `electrical_final` from the validated staging schema. Without it, appends the substation to the existing schema.

The importer treats trimmed, case-insensitive asset IDs as globally unique across DUET's asset layers. It checks incoming IDs against `electrical_final` before creating a staging schema. If an ID already exists, it reports the asset ID and layer and exits. It checks again under database locks before committing all layers in one transaction. Each destination table also gets a unique index on its normalized asset IDs. Blank source substation fields inherit the selected substation. Conflicting substation values are rejected.

The final JSON line records the outcome, source checksum, and layer counts when available. Capture stdout in your job logs for the import history. Failed staging schemas remain for inspection (drop or review them before retrying). Dry runs execute the live checks and roll back row changes; PostgreSQL sequence values can still advance.

Distribution lines must have both endpoint IDs. Those IDs may reference assets outside the file. Assign an approved asset ID in the source dataset when a feature is missing one. The importer rejects the batch and reports the layer and source row.

To start over on a local database, drop the old schema first (this deletes all loaded data):
```sql
DROP SCHEMA electrical_final CASCADE;
```

Expected result for the SS1 file is `<table>: validated N rows` for each table, then `Validated import complete in electrical_final`:

| GeoPackage layer | PostGIS table (schema `electrical_final`) | Rows |
|---|---|---|
| SS1 — Air cb | `"air cb"` | 3 |
| SS1 — Breaker | `breaker` | 14 |
| SS1 — Bus Coupler | `"bus coupler"` | 1 |
| SS1 — Busbar | `"bus bar"` | 4 |
| SS1 — Distribution_line | `"distribution line"` | 58 |
| SS1 — Distribution_transformer | `"distribution Transformer"` | 3 |
| SS1 — Fuse | `fuse` | 3 |
| SS1 — Load_break_switch | `"load breaker Switch"` | 15 |
| SS1 — Poles | `pole` | 11 |
| SS1 — Structure boundary | `"Structure boundary"` | 3 |
| SS1 — Switch | `"Switch"` | 5 |

The table names are exactly what the backend queries, so do not rename them.

### 5.5 Configure the backend
Create `backend/.env` (it is git-ignored) from `.env.example`:
```powershell
Copy-Item .env.example .env
```
The settings have **no defaults**, so these variables must all be present or the backend will not start (it fails with a "Field required" validation error): `APP_ENV`, `DEBUG`, `HOST`, `PORT`, `DB_SCHEMA`, `DATABASE_URL`, `CORS_ORIGINS`, `GEOSERVER_URL`, `GEOSERVER_WORKSPACE`, `GEOSERVER_WMS_URL`, `GEOSERVER_ADMIN_USER`, `GEOSERVER_ADMIN_PASSWORD`. Edit the values you need:
```dotenv
DB_USER=postgres
DB_PASSWORD=YOUR_POSTGRES_PASSWORD
DB_NAME=electrical_final
DB_SCHEMA=electrical_final
DATABASE_URL=postgresql://postgres:YOUR_POSTGRES_PASSWORD@localhost:5432/electrical_final
```
- **`DB_SCHEMA` must be `electrical_final`.** The example file's `electrical` is the wrong schema for this data.
- The app connects using **`DATABASE_URL`**. `${...}` placeholders in `.env.example` are expanded, but your password is inserted exactly as written. If it contains special characters, write the URL out in full with those characters URL-encoded (for example `@` becomes `%40`).
- The `GEOSERVER_*` values only need to exist if GeoServer is not installed. Placeholders are fine (see section 8).
- `DEBUG` accepts `true`/`false`; the value `release` is treated as `false`.

Check what the app reads:
```powershell
python -c "from app.config import settings as s; print(s.DB_SCHEMA, s.DATABASE_URL)"
```

### 5.6 Run the backend
```powershell
uvicorn app.main:app --reload --port 8000
```
Open http://localhost:8000/health. `database` should be `connected`. An overall status of `degraded` is normal when GeoServer is not installed. Interactive API docs are at http://localhost:8000/docs.

### 5.7 Run the frontend
In a second terminal:
```powershell
cd frontend
npm install
npm start
```
Open http://localhost:4200. The backend must be running. The frontend reads its settings from `frontend/src/app/utils/config.ts` (API base URL `http://127.0.0.1:8000/api/v1` and the map tile settings), **not** from a `.env` file. Change the values there if needed.

---

## 6. Verify everything works

With the backend running, run the smoke test from `backend/` (it needs only Python, not the venv):
```powershell
python scripts\smoke_test.py
```
It prints `PASS`/`FAIL` per check and a final `N/N checks passed`. Expected values are for the SS1 data:

| Check | Expected |
|---|---|
| `/health` | `database` is `connected` |
| `GET /api/v1/devices` | 43 items (`/devices/SS01-TR01` returns 200; an unknown ID returns 404) |
| `GET /api/v1/junctions` | 16 items |
| `GET /api/v1/lines` | 58 items |
| `GET /api/v1/substations` | 1 item (`SS01`) |
| `GET /api/v1/substations/SS01/components` | 120 items (`/components/fuse` returns 3) |
| `POST /api/v1/network/trace` with `{"start_asset_id":"SS01-TR01","direction":"downstream"}` | 15 lines traced, 16 devices energized |
| `PATCH /api/v1/switches/SS01-NEP-IC1/toggle` | flips `CLOSED`/`OPEN`; while open, a downstream trace stops at it; the test toggles it back |
| `GET /api/v1/circuits` | 11 circuits over 58 sections, 11 structures (`/circuits/<unknown>` and `/structures/<unknown>/circuits` return 404; `?infrastructure=bogus` returns 400) |

To test the circuit logic without PostgreSQL, run `python scripts\circuit_offline_test.py` from `backend/`. It runs the real API code against `SS1_final.gpkg`.

GeoServer and the frontend are reported as `INFO` (not failures) when they are not running. To point the test at other addresses: `python scripts\smoke_test.py --api http://127.0.0.1:8000 --frontend http://localhost:4200`.

For the UI, open http://localhost:4200 and check that the map loads, that the asset-class dropdown lists the asset classes, and that the browser console (F12) shows no failed requests to the API.

---

## 7. Troubleshooting

| Symptom | Cause / fix |
|---|---|
| Backend fails at startup with `ValidationError ... Field required` | A required variable is missing from `backend/.env`. Compare it with `.env.example` (section 5.5). |
| `ModuleNotFoundError: No module named 'app.routes.gis'` | `backend/app/routes/gis.py` is missing. It was previously excluded by `.gitignore`. Pull the latest code. |
| `GET /api/v1/substations` returns 500, `column "x_source_s" does not exist` | You are on an older version of `network_controller.py`. The query must use `to_jsonb(t)->>'x_source_s'`. |
| Empty lists or `relation ... does not exist` | `DB_SCHEMA` is not `electrical_final`, or the loader has not been run against the database in `DATABASE_URL`. |
| `password authentication failed` / `/health` says disconnected | Wrong password in `DATABASE_URL`, or PostgreSQL is not running. |
| Loader: `ogr2ogr must be on PATH` / `psql must be on PATH` | Add the tool's folder to `PATH` in the same terminal (section 5.4). On Windows with QGIS, use the OSGeo4W Shell. |
| Loader: `database "<your user>" does not exist` | `PGDATABASE` is not set in this terminal, so `psql` tried a database named after your user. |
| Loader: `electrical_final already exists` | `--initialize` only works when the schema is absent. Drop the old schema (section 5.4), or run without `--initialize` to append a substation. |
| `could not load library ... postgis-3.dll` (Windows) | A DLL that PostGIS depends on is missing, for example `libwinpthread-1.dll`. Reinstall the PostGIS bundle through Stack Builder. Also check that Windows Smart App Control or antivirus is not blocking PostgreSQL DLLs. |
| `psql` not recognised (Windows) | Add `C:\Program Files\PostgreSQL\<version>\bin` to PATH (see 5.2), or use pgAdmin. |
| `npm start` fails | Check `node -v` is 18.13+ and run `npm install` again. |

---

## 8. GeoServer (optional)

The frontend does not use GeoServer. The backend uses it only to report its status in `/health` and `/api/v1/gis/*`, and to clear GeoServer's tile cache after a switch toggle (skipped if GeoServer is unreachable). The `GEOSERVER_*` variables must still be present in `.env`, with placeholders if GeoServer is not installed.

If you do run GeoServer, the backend expects:
- the REST API at `GEOSERVER_URL` and a login matching `GEOSERVER_ADMIN_USER` / `GEOSERVER_ADMIN_PASSWORD`
- a workspace named by `GEOSERVER_WORKSPACE` (`duet`)
- published layers named `air_cb`, `breaker`, `bus_bar`, `bus_coupler`, `distribution_line`, `distribution_transformer`, `fuse`, `load_break_switch`, `pole`, `structure_boundary` and `switch`

### 8.1 Install (Windows)
1. Install **Java 17 or 21** (for example Eclipse Temurin JDK 21). Newer JDKs such as 25 are not supported by GeoServer.
2. Download the GeoServer Windows installer from https://geoserver.org/download (or the SourceForge project page) and run it. This setup was tested with GeoServer 3.0.2 (Jetty).
3. The installer puts GeoServer in `C:\Program Files\GeoServer`. That folder is **not writable** for a normal user, so GeoServer cannot create its work folder there and `http://localhost:8080/geoserver` answers `503`. Run a copy from a folder you own instead:
   ```powershell
   Copy-Item "C:\Program Files\GeoServer" "C:\GeoServer" -Recurse -Force
   New-Item -ItemType Directory -Force "C:\GeoServer\data_dir" | Out-Null
   ```
   The installer does not ship a data directory, so GeoServer creates a default configuration in the empty `C:\GeoServer\data_dir` on first start (login `admin` / `geoserver`; change the password for anything shared).

### 8.2 Start GeoServer
The installer sets a system-wide `GEOSERVER_HOME` that points at Program Files, so the launcher must override it. Create a launcher once:
```powershell
@'
@echo off
set JAVA_HOME=C:\Users\<you>\AppData\Local\Programs\Eclipse Adoptium\jdk-21.x.x-hotspot
set GEOSERVER_HOME=C:\GeoServer
set GEOSERVER_DATA_DIR=C:\GeoServer\data_dir
cd /d C:\GeoServer\bin
call startup.bat
'@ | Set-Content "$env:USERPROFILE\Desktop\start_geoserver.bat"
```
Adjust `JAVA_HOME` to your JDK folder. Double-click `start_geoserver.bat` and **leave its window open**; closing it stops GeoServer. GeoServer is not a background service here, so start it again after a reboot. Wait about a minute, then open http://localhost:8080/geoserver. The log line `Deployment monitoring of [...]` should show `C:\GeoServer\webapps`.

### 8.3 Configure
In the GeoServer web admin (http://localhost:8080/geoserver):

1. **Workspace:** Data -> Workspaces -> Add new workspace. Name `duet`, namespace URI `http://duet.local`.
2. **Store:** Data -> Stores -> Add new Store -> PostGIS. Workspace `duet`, name `electrical_final`, host `localhost`, port `5432`, database `electrical_final`, schema `electrical_final`, plus your PostgreSQL user and password.
3. **Layers:** Data -> Layers -> Add a new layer -> `duet:electrical_final`. For each table click Publish, set the **Name** from the table below, leave the declared SRS as `EPSG:4326`, click **Compute from data** (native bounding box), then **Compute from native bounds** (lat/lon bounding box), and Save. Saving fails with `Field 'latLonBoundingBox' is required` if you skip the compute buttons.

| Table | Layer name |
|---|---|
| `air cb` | `air_cb` |
| `breaker` | `breaker` |
| `bus bar` | `bus_bar` |
| `bus coupler` | `bus_coupler` |
| `distribution line` | `distribution_line` |
| `distribution Transformer` | `distribution_transformer` |
| `fuse` | `fuse` |
| `load breaker Switch` | `load_break_switch` |
| `pole` | `pole` |
| `Structure boundary` | `structure_boundary` |
| `Switch` | `switch` |

Check one layer under Data -> Layer Preview (OpenLayers); the network should draw on a map.

### 8.4 Connect the backend
Set these in `backend/.env` (the username is **lowercase**), then restart uvicorn, because `.env` is read only at startup:
```dotenv
GEOSERVER_URL=http://localhost:8080/geoserver
GEOSERVER_WORKSPACE=duet
GEOSERVER_WMS_URL=http://localhost:8080/geoserver/duet/wms
GEOSERVER_ADMIN_USER=admin
GEOSERVER_ADMIN_PASSWORD=geoserver
```
Verify with `python scripts\smoke_test.py` (the GeoServer check should pass and report 11 layers), `GET /health` (GeoServer connected), `GET /api/v1/gis/geoserver/status` and `GET /api/v1/gis/layers`.

### 8.5 GeoServer troubleshooting
| Symptom | Cause / fix |
|---|---|
| Start Menu shortcut asks for access and closes | It points at the locked Program Files copy. Use `start_geoserver.bat` (section 8.2). |
| `No valid GeoServer data directory could be located` | `GEOSERVER_DATA_DIR` is not set or the folder does not exist. |
| `503` page, log has `Unable to create temp dir ... Program Files\GeoServer\work` | GeoServer is running from Program Files. Set `GEOSERVER_HOME=C:\GeoServer` as in the launcher. |
| `Unable to determine data directory` | `GEOSERVER_DATA_DIR` points to a folder that does not exist. Create it. |
| `/health` shows a 401 for GeoServer | Wrong `GEOSERVER_ADMIN_USER` / `GEOSERVER_ADMIN_PASSWORD` in `.env`. |
| `/api/v1/gis/layers` lists fewer than 11 | A layer name does not match the table above. |

---

## 9. Notes for contributors

- Work on a branch and open a pull request; do not commit directly to `main`.
- Never commit `.env`, `venv/` or `node_modules/` (they are git-ignored).
- `frontend/src/app/utils/config.ts` contains a map-tile API key. Do not publish it publicly, and rotate it if the repository is ever made public.
- `routes/gis.py` is a minimal implementation exposing `GeoServerService` helpers. Replace it if a fuller version exists.
- See section 10 for the day-to-day Git workflow.

---

## 10. Git workflow: push your branch, then bring in `main`

Replace `abhijeet` with your own branch name.

### 10.1 Push your work
```powershell
git status
git add README.md backend/scripts/smoke_test.py      # add only the files you changed, never .env
git commit -m "Describe your change"
git push -u origin abhijeet                          # -u only the first time
```
Then open a pull request from `abhijeet` into `main` on GitHub.

### 10.2 Pull the latest `main` into your branch
```powershell
git fetch origin
git merge origin/main
```
- If Git reports conflicts, open each listed file, keep the right parts between the `<<<<<<<` / `=======` / `>>>>>>>` markers, then run `git add <file>` and `git commit`. To abandon the merge, run `git merge --abort`.
- If nothing is reported as changed, your branch already contains `main`.
- Push the result: `git push`.

### 10.3 After pulling, refresh your local setup
1. Compare `backend/.env.example` with your `backend/.env` (for example `git diff ORIG_HEAD HEAD -- backend/.env.example` right after the merge). New variables must be added to your `.env` or the backend will not start.
2. `pip install -r requirements.txt` in `backend/` (venv active), and `npm install` in `frontend/`.
3. If `load_gpkg.py` or the data changed, reload as described in section 5.4.
4. Restart uvicorn, make sure GeoServer is running (section 8.2) if you use it, and run `python scripts\smoke_test.py`.
