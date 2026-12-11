# 🛰️ SkyWeaver

A reactive architecture for urban-airspace Command-and-Control, combining a shared-state repository, an explicit dependency graph, a synchronous communication bus, and a GIS scene-projection pipeline.

This repository accompanies the paper *"SkyWeaver: A Reactive Command-and-Control Platform for Urban Airspace Planning"* (SIGE 2026), by Davi Guanabara de Aragão, Cesar Augusto Cavalheiro Marcondes, Filipe Alves Neto Verri, and Marcos R. O. A. Máximo — Autonomous Computational Systems Lab (LAB-SCA), Aeronautics Institute of Technology (ITA).

---

## What is SkyWeaver?

SkyWeaver explores how a Command-and-Control platform can maintain a consistent, traceable representation of urban airspace—heliports, droneport candidates, restrictions, and routing—as that representation continuously changes. Instead of recomputing the entire operational picture on every change, SkyWeaver tracks dependencies between artifacts explicitly and re-executes only the units affected by a given mutation.

The architecture is organized around four mechanisms:

- **Dependency Management** — an explicit data-flow graph connecting producer-consumer units, so that only the subgraph affected by a change is re-executed.
- **Shared-State Synchronization** — a single authoritative repository, with nodes registering typed contracts for the state they consume, mutate, and produce.
- **Bus Coordination** — a synchronous, split-phase communication protocol that makes every request, reply, and broadcast observable and causally traceable.
- **Geospatial Scene Projection** — materializes the synchronized state into an interactive GIS scene, decoupled from the backend's internal computation.

A case study built around the Rio de Janeiro metropolitan region validates this organization: heliports (DECEA registry), droneport candidates (ABRASCE shopping centers), a Single-Linkage HAC backbone over a hexagonal navigable-airspace grid, and operational restrictions are integrated into a single runtime. A controlled-recomputation experiment shows that mutating a single intent re-executes only one of seven operational units.

The version published at SIGE 2026 implements these mechanisms in an in-tree core (Depot, Outpost, Parcel, the bus); it is the tag `paper-sige2026-camera-ready`. Since issue 6 the computation runs on [Reed](https://github.com/aam-cloudsky/Reed), the dataflow engine extracted from that core (Reed 3.0.0 since issue 9): `src/skyweaver/flow.py` declares it as a Reed flow of thirteen functions (see "Computation as a Reed flow" below). On this version, adding or removing a droneport re-executes 3 of the 13 functions and toggling a restriction re-executes 4 (`experiments.py`).

For a deeper explanation of the runtime, the GIS boundaries and the scene materialization pipeline, see `src/skyweaver/application/read-me.md` and `project_description.md`.

---

## Status

SkyWeaver is an **architectural proof of concept**, not an operationally validated Command-and-Control system. It has not been evaluated with human operators, real-time traffic, or certified ATM infrastructure.

Current state:

- The backend pipeline (YAML loading, source ingestion, domain projection, hex-grid discretization, restriction handling, backbone routing) is implemented as a Reed flow and reproduces the scenes of the SIGE 2026 version (`tests/test_reference_scenes.py`).
- The frontend renders the synchronized geospatial scene (heliports, droneports, restrictions, corridors).
- Adding a droneport from the map is exposed; removing droneports and toggling restrictions are available through the API only. The map applies updated scenes received over the WebSocket.
- With the service of Loom running, the map shows aircraft flying straight corridors between the droneports, with start, pause and reset of the run and the simulated clock (`documentation/loom.md`). Without it, everything else works as before.
- Every known bug, open or fixed, is listed with the steps to reproduce it in `documentation/known_bugs.md`.

---

## Tech Stack

**Backend:** Python (≥3.12), Reed 3.0.0 (`reed-sync`), FastAPI (WebSocket interface), GeoPandas, Shapely, igraph, PyYAML

**Frontend:** Vue 3, TypeScript, Vite, Pinia, MapLibre GL, deck.gl, Turf.js

---

## Getting Started

### 1. Backend dependencies

SkyWeaver depends on [Reed](https://github.com/aam-cloudsky/Reed), a public repository, pinned to `git+https://github.com/aam-cloudsky/Reed.git@v3.0.0`; no credentials are needed. With [uv](https://docs.astral.sh/uv/):

```bash
uv python install 3.12
uv venv --python 3.12 .venv
uv pip install --python .venv/bin/python -e ".[dev]"
```

or, with Poetry, `poetry install`. To work on Reed and SkyWeaver together, install Reed from the sibling checkout first (`uv pip install --python .venv/bin/python -e ../Reed`).

> **Windows note:** GeoPandas/Shapely depend on GDAL. If you hit GDAL-related install errors, the most reliable workaround is to run the commands above in a Python 3.12 environment that already has GDAL configured (e.g., the one bundled with QGIS).

### 2. Frontend dependencies

```bash
cd frontend
npm install
cp .env.example .env
cd ..
```

The frontend reads the backend address from `frontend/.env`; without it the map stays "Offline" (B2).

### 3. Run the system

```bash
.venv/bin/python examples/droneport_experiment/run_system.py
```

This starts the backend runtime, the FastAPI/WebSocket server, and the frontend development server.

### 3b. Run it with traffic (the service of Loom)

With a checkout of [Loom](https://github.com/aam-cloudsky/loom) that has its service next to this repository (`../Loom`, or `LOOM_DIR`):

```bash
cd frontend && npm ci && npm run build && cd ..
.venv/bin/python examples/droneport_experiment/run_with_loom.py
```

Open http://127.0.0.1:8000, choose a rate and press Start: aircraft fly the straight corridors of the scene, with the simulated clock in the top bar. In containers: `docker compose up --build`. The configuration, the endpoints, the messages and the limits are in [`documentation/loom.md`](documentation/loom.md).

### 4. Run the tests

```bash
.venv/bin/python -m pytest
.venv/bin/python tools/record_reference_scenes.py --check-determinism
```

The suite compares the scene after each step of a reference sequence (startup, add a vertiport, remove it, toggle a restriction, toggle it back) with the files in `tests/reference/`, recorded before the migration to Reed. GitHub Actions runs the same commands on every push (`.github/workflows/ci.yml`), with no secrets.

---

## Computation as a Reed flow

Each step is a function of typed, immutable values (`src/skyweaver/model/`). Reed runs a function when its inputs change and keeps the latest value of each type.

```text
ConfigPath → Configuration → SourceGeoData → Domain → HexGrid
Heliports, CandidateVertiports            (aligned to the domain)
HeliportCells                             (cells holding a heliport)
BaseVertiports                            (candidates off heliport cells)
Vertiports        ← VertiportEdits        (fed by add / remove intents)
RestrictedCells   ← RestrictionToggles    (fed by the toggle intent)
AirspaceGraphPack → Routes → StraightCorridors → SceneSnapshot
StraightCorridors → LoomSession           (async: a session in the service of Loom)
RunCommand        → RunState              (async: start, pause, reset of a run)
```

The last two are the remote control of the service of Loom; with no address of the service they answer that Loom is off. Frames of aircraft do not pass through the flow: a relay of the backend sends them to the browser (`documentation/loom.md`).

`ApplicationRuntime` owns the Reed session. Each intent is one transaction under a lock: read the snapshot, decide the value to feed (`application/handlers/intent_rules.py`), feed, push and wait, read the scene, notify subscribers.

In Reed 3 a session runs its propagations on a thread of its own, and `push()` returns as soon as Reed takes the submission. SkyWeaver reads the scene right after each push, so it pushes through `skyweaver.flow.push_and_wait`: it waits until the work of that push is done and raises the error of a node, if any. The behavior is the one of Reed 2 (the same scenes, the same functions re-executed). The session must be closed: `ApplicationRuntime` and `ApplicationContext` have `close()` and work with `with`, and the server closes the context when the application shuts down. The tests fail if a session is left open.

The state of the session can be read without changing it: `GET /reed/nodes` returns, for every node of the flow, its state in Reed 3 (idle, running, waiting, returned, failed, cancelled), the revision of its last value, the submission of its last change and the error of its last call; `GET /reed/trace?limit=N` returns the last events of Reed's execution trace.

---

## MCP server

`skyweaver.mcp_server` offers the interface for programs as tools to a language model, so that an assistant can drive SkyWeaver end to end and report what it saw. It is a client of the backend, like the dashboard: it calls the HTTP API and the WebSocket and adds no behavior.

| Tool | What it does |
|---|---|
| `start_local_server`, `stop_local_server`, `local_server_log` | Start a backend on this machine (`examples/droneport_experiment/run_server.py`), stop it, read its log |
| `health`, `get_scene` | Whether the backend answers; the scene, as layer counts or in full |
| `add_vertiport`, `remove_vertiport`, `toggle_restriction` | The three intents, at a WGS84 point; each returns the scene after it |
| `wait_next_scene` | Listen on the WebSocket, optionally send one intent, count the updates separately from the initial scene |
| `node_states`, `recent_trace` | The Reed session, read only |

Install the extra and register the server (stdio) in Claude Code:

```bash
uv pip install --python .venv/bin/python -e ".[dev,mcp]"
claude mcp add skyweaver -- /absolute/path/to/SkyWeaver/.venv/bin/skyweaver-mcp
```

or in the Claude desktop app, in its configuration file of MCP servers:

```json
{"mcpServers": {"skyweaver": {"command": "/absolute/path/to/SkyWeaver/.venv/bin/skyweaver-mcp"}}}
```

By default the tools talk to `http://127.0.0.1:8000`; set `SKYWEAVER_URL` for another backend, or call `start_local_server` first. `tests/test_mcp_server.py` runs the proving sequence through an MCP client with no assistant: a backend answers, a droneport is added, the scene read back contains it, and every node of the flow settled.

---

## Roadmap

Planned directions (see also the Future Work section of the SIGE 2026 paper):

- Interactive frontend controls for issuing intents directly from the geospatial scene.
- Artifact versioning, so each produced artifact retains a history of prior states.
- Configurable invalidation policies (single-dependency vs. all-dependencies triggers).
- A human-in-the-loop confirmation step preceding execution.
- Persistence of complete state snapshots to construct and compare planning scenarios.
- An auditability and reproducibility mechanism built on structured provenance records.

---

## Citation

If you use this work, please cite:

```bibtex
@inproceedings{aragao2026skyweaver,
  title     = {SkyWeaver: A Reactive Command-and-Control Platform for Urban Airspace Planning},
  author    = {Aragão, Davi Guanabara de and Marcondes, Cesar Augusto Cavalheiro and Verri, Filipe Alves Neto and Máximo, Marcos R. O. A.},
  booktitle = {Proceedings of SIGE 2026},
  year      = {2026}
}
```

*(fill in volume/pages/DOI once the proceedings are indexed)*

---

## Acknowledgments

This work was partially funded by CNPq (Grant No. 307525/2022-8) and by the National Civil Aviation Secretariat (SAC) under Grant No. TED n. 11525720240005-003882/2024, through the ITA AAM SAC INOVAAC 2 program.

---

## Contributing

This is an active research prototype maintained by a single contributor. Issues and suggestions are welcome; please open an issue before submitting a pull request.

---
