# Traffic on the map: SkyWeaver and the service of Loom

SkyWeaver computes a network of droneports and corridors. The service of Loom
simulates aircraft flying it. SkyWeaver is a client of that service: it sends
the network, commands a run and draws the aircraft. It does not import Loom.

Loom is optional. With no address of its service, SkyWeaver works as before
and the map says that Loom is off.

## Run it

Both as local processes, with a checkout of Loom next to this repository
(`../Loom`, or `LOOM_DIR`):

```bash
cd frontend && npm ci && npm run build && cd ..
python examples/droneport_experiment/run_with_loom.py
```

Open http://127.0.0.1:8000, choose a pace and press Start.

In containers:

```bash
docker compose up --build
```

`LOOM_CONTEXT` names where the Dockerfile of Loom is (default `../Loom`). Only
SkyWeaver is published, on port 8000.

With the frontend in development (`npm run dev`), start the service of Loom,
then the backend with `SKYWEAVER_LOOM_URL=http://127.0.0.1:8100`.

## What happens

```
Routes + Vertiports + HexGrid + RestrictedCells ─▶ StraightCorridors ─▶ scene layer "corridors"
StraightCorridors + Configuration ─▶ open_loom_session ─▶ LoomSession
RunCommand (fed by /simulation/...) ─▶ command_loom_run ─▶ RunState

service of Loom ══ stream ══▶ relay (projection) ══ /ws/traffic ══▶ browser
```

- **Straight corridors.** Which droneports are joined stays with the routing.
  Each route becomes the straight segment between its two droneports, in the
  local frame of the domain, in meters. A segment that passes over a restricted
  cell is listed (`crosses_restricted`) and drawn in amber. It is still flown:
  the rule that forbids it is not decided.
- **The remote control.** Two `async def` nodes of the flow of Reed.
  `open_loom_session` opens a session with the present network each time the
  corridors change, and closes the previous one. `command_loom_run` sends
  start, pause and reset. Their values say when Loom is off, not reachable or
  refuses; they never fail the flow. Both appear in `GET /reed/nodes` and
  `GET /reed/trace`.
- **The relay.** Frames do not pass through the flow. A thread of the backend
  subscribes to the stream of the session, projects each position to longitude
  and latitude with the projection of the domain, joins the state of the run,
  and keeps the latest message. Each browser receives the latest message on
  `/ws/traffic`; a slow browser loses messages and delays nobody. The relay
  asks for about eight frames for each real second, whatever the rate.
  When the run is slower than the rate asked, the period follows the rate
  reached, so the frames keep arriving about eight times a second.
- The relay makes no reading of its own: it subscribes with `"state": true`
  and each frame of Loom carries the state of the run. It asks for a new
  period only when the present one is off by more than a quarter.
- A click on a droneport opens its window on the map, with its counts.
- The page does not draw the frames as they arrive. It keeps the last frames
  in a short queue and a playhead runs through them about two frames behind
  the newest one, at the pace the frames themselves show
  (`frontend/src/core/state/trafficMotion.ts`). The picture is late by about a
  quarter of a second, and it is continuous. Nothing is drawn ahead of the
  newest frame. Check: `node --experimental-strip-types
  tools/check_traffic_motion.mjs`.
- The pace of a run on the page: real time (rate 1), 2, 5 or 10 times real
  time, or Max. Max asks for rate 1000, more than a machine reaches, so the
  run goes as fast as the machine simulates it and the page shows the rate
  reached.
- The state of the run carries, for each droneport, the aircraft parked with
  no package assigned, the aircraft based there and the packages waiting. The
  map writes them over each droneport as `ready/based · waiting`, and a click
  on a droneport shows them in the inspector. The droneport at place `i` of
  the scene is `D<i>` for Loom.
- Icons: a pad with an aircraft for a place; a quadcopter seen from above for
  an aircraft in flight, full with a package and hollow when it returns empty
  (decision of 2026-11-21).

## Configuration

The section `loom` of `config.yaml`:

| Entry | Default | Meaning |
|---|---|---|
| `url` | none | The address of the service. The variable `SKYWEAVER_LOOM_URL` replaces it. With neither, Loom is off. |
| `rate` | 5.0 | Simulated seconds for each real second, asked at start when the request names none. |
| `fleet` | 1 | Aircraft at each end of each corridor. |
| `both_ends` | true | With false, only the first droneport of each corridor has aircraft, which halves the traffic. |
| `demand_interval` | 600.0 | Simulated seconds between two packages on each directed leg (the toy demand of the service). |
| `lane` | width 10, min_speed 5, reserve 0.2, operating_speed 15 | The lane values of every corridor (m, m/s, share, m/s). |
| `aircraft` | the reference aircraft of Loom | radius, v_max, a_max, b_max, j_max, t_react. |

These values are placeholders of a demonstration. They are not study values.

## Endpoints

| Request | Effect |
|---|---|
| `GET /simulation` | The state: Loom (off, unreachable, refused, ready), the session, the number of corridors, the default rate and the last state of the run. |
| `POST /simulation/start` with `{"rate": 5.0}` (optional) | Starts or resumes the run. |
| `POST /simulation/pause` | Pauses it. |
| `POST /simulation/reset` | Back to time zero. |

A command answers 503 with the reason when Loom is off or not reachable, and
409 when Loom refuses it.

A message of `/ws/traffic`:

```json
{"type": "traffic", "loom": "ready", "detail": "", "session": "s3", "corridors": 16,
 "seq": 42, "time": 42.0,
 "aircraft": [{"id": "D3>D8#1", "lon": -43.3512, "lat": -22.9701, "state": "loaded"}],
 "run": {"mode": "running", "time": 42.0, "rate_asked": 5.0, "rate_reached": 4.9,
         "packages": {"released": 32, "waiting": 0, "in_flight": 20, "delivered": 12, "lost": 0},
         "aircraft": {"active": 20, "lost": []}, "collisions": 0}}
```

An aircraft is `origin>destination#n`, with the droneports named `D0`, `D1`,
in the order of the layer `vertiports`. `loaded` carries a package;
`returning` flies back empty.

## Limits to know

- **The pace.** The cost of a run follows the aircraft flying. On a machine of
  two cores, about 30 aircraft follow real time and about 16 run at twice real
  time. The map shows the rate reached next to the rate asked. The corridors
  measure 1.5 to 11 km, so at 15 m/s the longest takes 12 minutes: zoom in on
  a short corridor to see the motion.
- **The toy demand** releases one package on each directed leg at each
  interval. With `both_ends: false` the legs that start at a droneport with no
  aircraft keep their packages waiting.
- **A new network is a new session.** An edit of the scene while a run is
  running opens a fresh session, idle at time zero.
- **A lost stream.** If the service stops, the badge says that Loom is not
  reachable. The next change of the corridors opens a session again.
- Not done here: tools of the MCP server for a run; the other measures of the
  transport; the rule against a corridor over a restricted cell.

## Tests

`tests/test_loom.py` uses a stand-in of the service (`tests/fake_loom.py`).
One test runs against a real service:

```bash
SKYWEAVER_TEST_LOOM_URL=http://127.0.0.1:8100 python -m pytest tests/test_loom.py
```

`tools/check_first_flight.mjs` drives the page in a browser (Playwright):
start, the clock advances, aircraft are drawn, pause, reset.
